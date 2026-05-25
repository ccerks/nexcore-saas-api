import sys
import os
from sqlalchemy import text

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.db.session import engine, Base
from app.models.tenant import Tenant
from app.models.user import User

def init_db():
    print("="*45)
    print(" 🛠️  NexCore Local Database Initializer  🛠️")
    print("="*45)
    print("\n[*] Creating Base Tables for Public Schema...")
    
    # Create the tables based on our current Models
    Base.metadata.create_all(bind=engine, tables=[Tenant.__table__, User.__table__])
    
    print("[+] Public schema initialized successfully!")
    print("[*] You can now safely run 'alembic upgrade head' and 'create_superadmin.py'.\n")

if __name__ == "__main__":
    init_db()
