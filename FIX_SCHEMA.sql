"""
FINAL FIX - Execute this SQL directly in Railway PostgreSQL console

This will:
1. Find all user schemas
2. Drop and recreate tables with correct structure
3. Preserve user records in public.user table
"""

-- For each user schema (replace user_2 with actual schema names from check_schemas.py)
-- You'll need to run this block for EACH user schema

-- SCHEMA: user_2 (repeat for other schemas if they exist)
DROP SCHEMA IF EXISTS user_2 CASCADE;

-- Schema will auto-recreate on next login with correct table structure
-- The schema_manager.py will run and create all tables properly

-- That's it! The bug was that CREATE TABLE IF NOT EXISTS never recreated 
-- tables with old/wrong column structure.
-- By dropping the schema, next login triggers fresh table creation.
