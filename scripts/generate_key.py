"""Print a new encryption key for stored login tokens.

Run:  python scripts/generate_key.py
Copy the line into your .env file (it is never committed). Keep a safe backup of the key:
if you lose it, you only need to log in to LinkedIn again.
"""

from cryptography.fernet import Fernet

print("TOKEN_ENCRYPTION_KEY=" + Fernet.generate_key().decode())
