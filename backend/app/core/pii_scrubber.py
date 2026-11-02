import re
from typing import Any

# Comprehensive PII patterns
EMAIL_PATTERN = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b')
PHONE_PATTERN = re.compile(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b')
PASSWORD_PATTERN = re.compile(r'(?i)(password|pwd\s*[:=]\s*)["\']?([^"\']+)["\']?', re.IGNORECASE)
TOKEN_PATTERN = re.compile(r'(?i)(token|access_token|refresh_token)\s*[:=]\s*["\']?([^"\']+)["\']?', re.IGNORECASE)
API_KEY_PATTERN = re.compile(r'(?i)(api_key|apikey|secret_key)\s*[:=]\s*["\']?([^"\']+)["\']?', re.IGNORECASE)
CREDIT_CARD_PATTERN = re.compile(r'\b(?:\d[ -]*){13,16}\b')
SSN_PATTERN = re.compile(r'\b\d{3}-?\d{2}-?\d{4}\b')


def scrub_value(value: Any) -> Any:
    """Scrub a single value for PII patterns."""
    if isinstance(value, str):
        # Scrub email addresses
        value = re.sub(EMAIL_PATTERN, '[email scrubbed]', value)
        # Scrub phone numbers
        value = re.sub(PHONE_PATTERN, '[phone scrubbed]', value)
        # Scrub password=value patterns
        value = re.sub(PASSWORD_PATTERN, r'\1[password scrubbed]', value)
        # Scrub token=value patterns
        value = re.sub(TOKEN_PATTERN, r'\1=[token scrubbed]', value)
        # Scrub api_key=value patterns
        value = re.sub(API_KEY_PATTERN, r'\1=[api_key scrubbed]', value)
        # Scrub credit card numbers (partial)
        value = re.sub(CREDIT_CARD_PATTERN, '[credit_card scrubbed]', value)
        # Scrub SSN patterns
        value = re.sub(SSN_PATTERN, '[ssn scrubbed]', value)
    return value


def scrub_dict(d: dict[str, Any]) -> dict[str, Any]:
    """Recursively scrub PII from a dictionary."""
    scrubbed = {}
    for key, value in d.items():
        if isinstance(value, dict):
            scrubbed[key] = scrub_dict(value)
        elif isinstance(value, list):
            scrubbed[key] = [scrub_item(item) for item in value]
        else:
            scrubbed[key] = scrub_value(value)
    return scrubbed


def scrub_item(item: Any) -> Any:
    """Recursively scrub PII from any item."""
    if isinstance(item, dict):
        return scrub_dict(item)
    elif isinstance(item, list):
        return [scrub_item(i) for i in item]
    elif isinstance(item, str):
        return scrub_value(item)
    else:
        return item


def scrub_pii(logger: Any, method_name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """
    Scrubs PII from log event dict.
    Handles emails, passwords, tokens, API keys, credit cards, and SSNs.
    """
    return scrub_dict(event_dict)
