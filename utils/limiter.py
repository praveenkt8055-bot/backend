# Placeholder limiter. Use slowapi or other library for production.
def rate_limit_check(key: str) -> bool:
    # Always allow in starter
    return True
