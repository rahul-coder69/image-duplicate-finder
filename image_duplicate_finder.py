import os
import hashlib
import shutil
import sqlite3
from multiprocessing import Pool, cpu_count
from tkinter import Tk, filedialog
from PIL import Image
import imagehash
from tqdm import tqdm

# ---------------- CONFIG ----------------
IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.bmp', '.gif', '.tiff')
PHASH_THRESHOLD = 5
DB_NAME = "image_hashes.db"
# ----------------------------------------

# ---------- GUI FOLDER PICKER ----------
def select_folder():
    root = Tk()
    root.withdraw()
    folder = filedialog.askdirectory(title="Select Image Folder")
    root.destroy()
    return folder

# ---------- HASH FUNCTIONS ----------
def md5_hash(path):
    hash_md5 = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            hash_md5.update(chunk)
    return hash_md5.hexdigest()

def phash_hash(path):
    with Image.open(path) as img:
        return str(imagehash.phash(img))

def process_image(path):
    try:
        return (path, md5_hash(path), phash_hash(path))
    except Exception:
        return None

# ---------- DATABASE ----------
def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS images (
            path TEXT PRIMARY KEY,
            md5 TEXT,
            phash TEXT
        )
    """)
    conn.commit()
    return conn

# ---------- SCAN & HASH ----------
def scan_images(folder):
    images = []
    for file in os.listdir(folder):
        if file.lower().endswith(IMAGE_EXTENSIONS):
            images.append(os.path.join(folder, file))
    return images

def hash_and_store(images, conn):
    cur = conn.cursor()
    existing = {row[0] for row in cur.execute("SELECT path FROM images")}

    new_images = [img for img in images if img not in existing]

    if not new_images:
        return

    with Pool(cpu_count()) as pool:
        for result in tqdm(pool.imap_unordered(process_image, new_images), total=len(new_images)):
            if result:
                cur.execute(
                    "INSERT OR IGNORE INTO images VALUES (?, ?, ?)",
                    result
                )
    conn.commit()

# ---------- FIND DUPLICATES ----------
def find_duplicates(conn):
    cur = conn.cursor()
    duplicates = []

    # Exact duplicates (MD5)
    cur.execute("""
        SELECT md5, GROUP_CONCAT(path)
        FROM images
        GROUP BY md5
        HAVING COUNT(*) > 1
    """)
    for _, paths in cur.fetchall():
        paths = paths.split(',')
        duplicates.extend(paths[1:])

    # Perceptual duplicates (pHash)
    cur.execute("SELECT path, phash FROM images")
    rows = cur.fetchall()

    for i in range(len(rows)):
        path1, hash1 = rows[i]
        h1 = imagehash.hex_to_hash(hash1)

        for j in range(i + 1, len(rows)):
            path2, hash2 = rows[j]
            h2 = imagehash.hex_to_hash(hash2)

            if h1 - h2 <= PHASH_THRESHOLD:
                duplicates.append(path2)

    return list(set(duplicates))

# ---------- MOVE DUPLICATES ----------
def move_duplicates(duplicates, base_folder):
    dup_folder = os.path.join(base_folder, "Duplicates")
    os.makedirs(dup_folder, exist_ok=True)

    for file in duplicates:
        try:
            shutil.move(file, dup_folder)
        except Exception as e:
            print(f"Failed to move {file}: {e}")

# ---------- MAIN ----------
def main():
    folder = select_folder()
    if not folder:
        print("No folder selected.")
        return

    conn = init_db()
    images = scan_images(folder)

    print(f"\nFound {len(images)} images. Hashing...\n")
    hash_and_store(images, conn)

    print("\nSearching for duplicates...\n")
    duplicates = find_duplicates(conn)

    if not duplicates:
        print("No duplicates found.")
        return

    print(f"\nDuplicates found: {len(duplicates)}\n")
    for d in duplicates:
        print(d)

    choice = input("\nMove duplicates to 'Duplicates' folder? (y/n): ").lower()
    if choice == 'y':
        move_duplicates(duplicates, folder)
        print("Duplicates moved.")

    conn.close()

if __name__ == "__main__":
    main()
