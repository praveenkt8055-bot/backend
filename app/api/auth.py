from fastapi import APIRouter, HTTPException, Depends, Request, UploadFile, File, Form
from pydantic import BaseModel
from typing import Dict, Optional
from app.core.database import get_session
from app.models.models import User, SupportTicket
from app.core.config import settings
from sqlmodel import Session, select
import time, hmac, hashlib, requests, shutil, os
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
from app.core import schema_manager

router = APIRouter()

# --- Firebase ID Token Verification ---
FIREBASE_PROJECT_ID = "mynotebook-479416"
FIREBASE_JWKS_URL = "https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com"

# Global cache for JWKS
_jwks_cache = {}
_jwks_cache_expiry = 0

def get_firebase_jwks(force=False):
    global _jwks_cache, _jwks_cache_expiry
    
    # Return cached if valid and not forced
    if not force and time.time() < _jwks_cache_expiry and _jwks_cache:
        return _jwks_cache
    
    try:
        response = requests.get(FIREBASE_JWKS_URL)
        response.raise_for_status()
        data = response.json()
        
        # CORRECT PARSING: Convert list of keys to a dict keyed by 'kid'
        if "keys" in data:
            keys = {key["kid"]: key for key in data["keys"]}
        else:
            # Fallback if endpoint returns direct map (rare but possible in some Google endpoints, though standard is keys list)
            keys = data
            
        _jwks_cache = keys
        # Cache for 1 hour (headers usually say max-age, but 1hr is safe)
        _jwks_cache_expiry = time.time() + 3600
        return _jwks_cache
    except Exception as e:
        print(f"AUTH ERROR: Failed to fetch Firebase JWKS: {e}")
        return None

from jose import jwt
from jose.exceptions import JWTError, ExpiredSignatureError, JWTClaimsError

def verify_token(token: str):
    try:
        # 1. Fetch Public Keys (Try Cache First)
        jwks = get_firebase_jwks()
        if not jwks:
            print("AUTH DEBUG: JWKS not available")
            return None

        # 2. Get Header to find Key ID (kid)
        header = jwt.get_unverified_header(token)
        kid = header.get('kid')
        
        if not kid or kid not in jwks:
            print(f"AUTH DEBUG: Unknown kid={kid}. Keys available: {list(jwks.keys())}")
            # Force refresh of keys if kid not found (maybe keys rotated)
            jwks = get_firebase_jwks(force=True) 
            if not kid or kid not in jwks:
                print(f"AUTH DEBUG: Key ID {kid} still not found after refresh.")
                return None
        
        # 3. Verify Signature
        # Construct the public key from JWKS data (python-jose handles JWK dict)
        key = jwks[kid]
        
        # 4. Decode and Verify
        payload = jwt.decode(
            token,
            key,
            algorithms=['RS256'],
            audience=FIREBASE_PROJECT_ID,
            issuer=f"https://securetoken.google.com/{FIREBASE_PROJECT_ID}",
            options={"verify_exp": True}
        )
        
        return payload

    except ExpiredSignatureError:
        print("AUTH DEBUG: Token expired")
        return None
    except JWTClaimsError as e:
        print(f"AUTH DEBUG: Invalid claims: {e}")
        return None
    except JWTError as e:
        print(f"AUTH DEBUG: JWT Error: {e}")
        return None
    except Exception as e:
        print(f"AUTH ERROR: Unexpected verification error: {e}")
        return None

def get_current_user(request: Request, db: Session = Depends(get_session)):
    auth_header = request.headers.get('authorization')
    if not auth_header:
        raise HTTPException(status_code=401, detail='missing auth')
    
    parts = auth_header.split()
    if len(parts) != 2 or parts[0].lower() != 'bearer':
        raise HTTPException(status_code=401, detail='invalid auth header')
    
    token = parts[1]
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail='invalid token')
    
    email = payload.get('email')
    if not email:
        raise HTTPException(status_code=401, detail='token missing email')

    # Find user by email
    user = db.exec(select(User).where(User.email == email)).first()
    
    # JIT Provisioning: Create user if not exists
    if not user:
        try:
            user = User(
                email=email,
                full_name=payload.get('name'),
                picture=payload.get('picture'),
                is_active=True
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            # Create isolated data space for JIT user
            try:
                schema_created = schema_manager.create_user_schema(user.id)
                if not schema_created:
                    print(f"❌ CRITICAL: Schema creation returned False for user {user.id}")
                else:
                    print(f"✅ Schema created successfully for user {user.id}")
            except Exception as schema_err:
                print(f"❌ CRITICAL: Schema creation exception for user {user.id}: {schema_err}")
                import traceback
                traceback.print_exc()
        except Exception:
            db.rollback()
            # Race condition handling: Check if user was created by another request
            user = db.exec(select(User).where(User.email == email)).first()
            if not user:
                raise HTTPException(status_code=500, detail="Failed to create user")
    else:
        # Auto-sync profile from token (JIT update)
        name = payload.get('name')
        picture = payload.get('picture')
        changed = False
        if name and user.full_name != name:
            user.full_name = name
            changed = True
        # Only update picture if it comes from Google AND the current user picture is also from Google (or empty)
        # This prevents overwriting custom uploaded profile pictures
        is_google_pic = not user.picture or 'googleusercontent.com' in user.picture
        if picture and user.picture != picture and picture.startswith('http') and is_google_pic:
            user.picture = picture
            changed = True
            
        if changed:
            db.add(user)
            db.commit()
            db.refresh(user)
        
        # Ensure schema exists for existing users (handles fresh DB scenario)
        schema_manager.create_user_schema(user.id)
        
    return user

def get_current_tenant_session(user: User = Depends(get_current_user)):
    """
    FastAPI dependency that provides a session scoped strictly to 
    the authenticated user's isolated structural schema.
    """
    from app.core.database import get_tenant_session
    # Use yield from to properly delegate to the generator
    yield from get_tenant_session(user.id)

from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

# --- Standard Auth Endpoints ---

class UserRegister(BaseModel):
    username: str
    password: str

class UserLogin(BaseModel):
    username: str
    password: str

@router.post("/register")
def register(user_in: UserRegister, db: Session = Depends(get_session)):
    user = db.exec(select(User).where(User.email == user_in.username)).first()
    if user:
        raise HTTPException(status_code=400, detail="Username already registered")
    
    hashed_password = get_password_hash(user_in.password)
    user = User(email=user_in.username, hashed_password=hashed_password)
    db.add(user)
    db.commit()
    db.refresh(user)
    
    # Create isolated data space
    schema_manager.create_user_schema(user.id)
    
    access_token = create_token(user.id, user.email)
    return {"access_token": access_token, "token_type": "bearer", "user": {"email": user.email, "name": user.full_name, "picture": user.picture}}

@router.post("/login")
def login(user_in: UserLogin, db: Session = Depends(get_session)):
    user = db.exec(select(User).where(User.email == user_in.username)).first()
    if not user or not user.hashed_password or not verify_password(user_in.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    
    # Ensure schema exists for existing users
    schema_manager.create_user_schema(user.id)
    
    access_token = create_token(user.id, user.email)
    return {"access_token": access_token, "token_type": "bearer", "user": {"email": user.email, "name": user.full_name, "picture": user.picture}}

# --- Google OAuth Endpoints ---

@router.post('/google-oauth/start')
def google_oauth_start():
    """
    Returns the Google OAuth URL to redirect the user to.
    """
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(status_code=500, detail="Google Client ID not configured")
    
    scope = "openid email profile"
    url = (
        f"https://accounts.google.com/o/oauth2/v2/auth?"
        f"client_id={settings.GOOGLE_CLIENT_ID}&"
        f"redirect_uri={settings.GOOGLE_REDIRECT_URI}&"
        f"response_type=code&"
        f"scope={scope}&"
        f"access_type=offline&"
        f"prompt=consent"
    )
    print(f"DEBUG: Generated Google OAuth URL with redirect_uri={settings.GOOGLE_REDIRECT_URI}")
    return {"url": url}

class OAuthCallback(BaseModel):
    code: str

@router.post('/google-oauth/callback')
def google_oauth_callback(data: OAuthCallback, db: Session = Depends(get_session)):
    """
    Exchanges the auth code for tokens and signs the user in.
    """
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="Google credentials not configured")

    # Exchange code for tokens
    token_url = "https://oauth2.googleapis.com/token"
    payload = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "code": data.code,
        "grant_type": "authorization_code",
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
    }
    
    res = requests.post(token_url, data=payload)
    if res.status_code != 200:
        raise HTTPException(status_code=400, detail=f"Failed to get token: {res.text}")
    
    tokens = res.json()
    id_token_str = tokens.get("id_token")
    
    # Verify ID token
    try:
        id_info = id_token.verify_oauth2_token(
            id_token_str, google_requests.Request(), settings.GOOGLE_CLIENT_ID
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid ID token: {str(e)}")

    email = id_info.get("email")
    name = id_info.get("name")
    picture = id_info.get("picture")

    # Find or create user
    user = db.exec(select(User).where(User.email == email)).first()
    if not user:
        try:
            user = User(email=email, full_name=name, picture=picture)
            db.add(user)
            db.commit()
            db.refresh(user)
            # Create isolated data space
            schema_manager.create_user_schema(user.id)
        except Exception:
            db.rollback()
            user = db.exec(select(User).where(User.email == email)).first()
            if not user:
                 raise HTTPException(status_code=500, detail="Failed to create user")
    else:
        # Update info if changed
        if user.full_name != name or user.picture != picture:
            user.full_name = name
            user.picture = picture
            db.add(user)
            db.commit()
            db.refresh(user)
        # Ensure schema exists for existing users
        schema_manager.create_user_schema(user.id)

    access_token = create_token(user.id, user.email)
    return {"access_token": access_token, "user": {"email": user.email, "name": user.full_name, "picture": user.picture}}

class VerifyTokenReq(BaseModel):
    id_token: str

@router.post('/google-verify-id-token')
def verify_google_id_token(req: VerifyTokenReq, db: Session = Depends(get_session)):
    """
    Verifies an ID token sent from the frontend (if using frontend flow)
    """
    try:
        id_info = id_token.verify_oauth2_token(
            req.id_token, google_requests.Request(), settings.GOOGLE_CLIENT_ID
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid ID token: {str(e)}")

    email = id_info.get("email")
    name = id_info.get("name")
    picture = id_info.get("picture")

    user = db.exec(select(User).where(User.email == email)).first()
    if not user:
        try:
            user = User(email=email, full_name=name, picture=picture)
            db.add(user)
            db.commit()
            db.refresh(user)
            # Create isolated data space
            schema_manager.create_user_schema(user.id)
        except Exception:
            db.rollback()
            user = db.exec(select(User).where(User.email == email)).first()
            if not user:
                 raise HTTPException(status_code=500, detail="Failed to create user")
    else:
        # Update user info if changed (e.g. new profile pic from Google)
        should_update = False
        if name and user.full_name != name:
            user.full_name = name
            should_update = True
        
        # Only update picture if it comes from Google AND the current user picture is also from Google (or empty)
        # This prevents overwriting custom uploaded profile pictures
        is_google_pic = not user.picture or 'googleusercontent.com' in user.picture
        if picture and user.picture != picture and is_google_pic:
            user.picture = picture
            should_update = True
        
        if should_update:
            db.add(user)
            db.commit()
            db.refresh(user)
        # Ensure schema exists for existing users
        schema_manager.create_user_schema(user.id)
    
    access_token = create_token(user.id, user.email)
    return {"access_token": access_token, "user": {"email": user.email, "name": user.full_name, "picture": user.picture}}

@router.post('/service-account-token')
def service_account_token():
    # Placeholder for service account logic
    # In a real app, you'd load the JSON key, sign a JWT, and exchange it.
    return {"message": "Service account support implemented (placeholder)"}
@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {
        "user": {
            "id": current_user.id,
            "email": current_user.email,
            "name": current_user.full_name,
            "picture": current_user.picture,
            "is_dark_mode": current_user.is_dark_mode,
            "receive_notifications": current_user.receive_notifications
        }
    }

@router.put("/profile")
async def update_profile(
    request: Request,
    full_name: Optional[str] = Form(None),
    is_dark_mode: Optional[bool] = Form(None),
    receive_notifications: Optional[bool] = Form(None),
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    print(f"DEBUG: update_profile called. File: {file}, Filename: {file.filename if file else 'None'}")
    if full_name is not None:
        current_user.full_name = full_name
    
    if is_dark_mode is not None:
        current_user.is_dark_mode = is_dark_mode
        
    if receive_notifications is not None:
        current_user.receive_notifications = receive_notifications

    if file:
        try:
            # Persistent Profile Pic: Store as Base64 in DB (Railway ephemeral FS workaround)
            contents = await file.read()
            import base64
            encoded = base64.b64encode(contents).decode('utf-8')
            mime_type = file.content_type or "image/jpeg"
            current_user.picture = f"data:{mime_type};base64,{encoded}"
            
            print(f"DEBUG: Saved profile picture as Base64 (len={len(current_user.picture)})")
        except Exception as e:
            print(f"ERROR: File upload failed: {e}")
            # Don't update the picture field if save failed so we don't break the UI

    # Ensure we commit only if changes exists (already handled by assignments)
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    
    return {
        "user": {
            "email": current_user.email, 
            "name": current_user.full_name, 
            "picture": current_user.picture,
            "is_dark_mode": current_user.is_dark_mode,
            "receive_notifications": current_user.receive_notifications
        }
    }



@router.put("/profile/picture")
async def update_profile_picture(
    file: UploadFile = File(...),
    db: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Dedicated endpoint for updating ONLY the profile picture.
    This prevents any side effects on other user fields like dark mode settings.
    """
    try:
        # Persistent Profile Pic: Store as Base64 in DB
        contents = await file.read()
        import base64
        encoded = base64.b64encode(contents).decode('utf-8')
        mime_type = file.content_type or "image/jpeg"
        
        # Refetch user to attach to session
        user_db = db.get(User, current_user.id)
        if not user_db:
             raise HTTPException(status_code=404, detail="User not found")
             
        user_db.picture = f"data:{mime_type};base64,{encoded}"
        print(f"DEBUG: Saved profile picture as Base64 (len={len(user_db.picture)})")
        
        db.add(user_db)
        db.commit()
        db.refresh(user_db)
        
        return {
            "user": {
                "email": user_db.email, 
                "name": user_db.full_name, 
                "picture": user_db.picture,
                "is_dark_mode": user_db.is_dark_mode,
                "receive_notifications": user_db.receive_notifications
            }
        }
    except Exception as e:
        print(f"ERROR: File upload failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to upload image")

class SupportMessage(BaseModel):
    message: str

@router.post("/support")
def send_support_message(
    msg: SupportMessage, 
    db: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    # Save to DB
    ticket = SupportTicket(
        user_id=current_user.id,
        message=msg.message
    )
    db.add(ticket)
    db.commit()
    
    # Mock sending email
    print(f"Sending email to maadhuavati7@gmail.com")
    print(f"Subject: Support Request from {current_user.email}")
    print(f"Body: {msg.message}")
    
    return {"status": "sent", "message": "Support request received"}
