import os
import shutil
import tkinter as tk
from tkinter import filedialog

IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.tif', '.gif', '.webp', '.heic', '.avif'}

def is_image_file(filename):
    return os.path.splitext(filename)[1].lower() in IMAGE_EXTS

def remove_empty_or_image_folders(base_folder):
    for root, dirs, files in list(os.walk(base_folder, topdown=False)):
        # Delete folder if only image files or empty
        if not dirs and (not files or all(is_image_file(f) for f in files)):
            for f in files:
                os.remove(os.path.join(root, f))
            os.rmdir(root)

def expand_single_subfolders(base_folder):
    changed = True
    while changed:
        changed = False
        for root, dirs, files in list(os.walk(base_folder, topdown=False)):
            if len(dirs) == 1 and not files:
                sub = os.path.join(root, dirs[0])
                # Move all contents up
                for name in os.listdir(sub):
                    src = os.path.join(sub, name)
                    dst = os.path.join(root, name)
                    # Handle name conflicts
                    if os.path.exists(dst):
                        base, ext = os.path.splitext(name)
                        n = 1
                        while os.path.exists(os.path.join(root, f"{base}-{n}{ext}")):
                            n += 1
                        dst = os.path.join(root, f"{base}-{n}{ext}")
                    shutil.move(src, dst)
                os.rmdir(sub)
                changed = True

def clean_folder(base_folder):
    remove_empty_or_image_folders(base_folder)
    expand_single_subfolders(base_folder)
    remove_empty_or_image_folders(base_folder)  # clean again after expansion

if __name__ == "__main__":
    tk.Tk().withdraw()
    folder = filedialog.askdirectory(title="Select Folder to Clean and Flatten")
    if folder:
        clean_folder(folder)
        print("Cleanup and expansion complete.")
