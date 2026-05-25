from app.db.session import SessionLocal
from sqlalchemy import text

db = SessionLocal()
db.execute(text("UPDATE public.alembic_version SET version_num='0734ee93074f' WHERE version_num='b79a69bc93e6'"))
try:
    db.execute(text("UPDATE tenant_eedfa3.alembic_version SET version_num='0734ee93074f' WHERE version_num='b79a69bc93e6'"))
except Exception as e:
    print(e)
db.commit()
print("Fixed!")
