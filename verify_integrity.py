import sys
import os
import asyncio

# Add src to path
sys.path.append(os.path.join(os.getcwd(), 'src'))

print("Checking module integrity...")

try:
    import src.main
    print("✅ main imported")
    
    from src.handlers.client import start, booking, availability
    print("✅ Client handlers imported")
    
    from src.handlers.admin import dashboard, analytics, broadcast, content_editor, actions
    print("✅ Admin handlers imported")
    
    from src.repositories import user, booking as booking_repo, venue, base
    print("✅ Repositories imported")
    
    from src.services import pdf_generator
    print("✅ Services imported")
    
    from src.db import models, database, enums
    print("✅ DB models imported")

    print("\n🎉 ALL MODULES VALID (No Syntax Errors)")
except Exception as e:
    print(f"\n❌ IMPORT ERROR: {e}")
    sys.exit(1)
