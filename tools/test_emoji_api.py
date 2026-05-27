"""测试表情 API"""
import sqlite3
from pathlib import Path

db_path = Path("data/emoji.db")
print(f"DB exists: {db_path.exists()}")

if db_path.exists():
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM emojis")
    print(f"Total emojis: {cursor.fetchone()[0]}")
    
    cursor.execute("SELECT id, hash, file_path, desc FROM emojis LIMIT 3")
    for row in cursor.fetchall():
        fp = row["file_path"]
        if "\\" in fp:
            fn = fp.split("\\")[-1]
        elif "/" in fp:
            fn = fp.split("/")[-1]
        else:
            fn = Path(fp).name
        print(f"ID: {row['id']}, file_name: {fn}, desc: {row['desc'][:30]}...")
    conn.close()
