#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import base64
import csv
import os
import sys
import traceback
from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

KB10 = 10 * 1024


@dataclass
class Candidate:
    raw_b64: str
    path: str
    exists: bool
    size: Optional[int]
    dirkey: str
    reason_deleted: Optional[str] = None


def decode_cell(cell: str) -> Optional[str]:
    s = cell.strip()
    if not s:
        return None
    try:
        return base64.b64decode(s).decode("utf-8", errors="strict")
    except Exception:
        return None


def stat_file(p: str) -> Tuple[bool, Optional[int]]:
    try:
        st = os.stat(p)
        return True, st.st_size
    except FileNotFoundError:
        print(f"[Warning] File not found: {p}")
        return False, None
    except Exception as e:
        print(f"[Warning] Cannot access file: {p} ({e})")
        return False, None


def size_rule_filter(cands: List[Candidate]) -> Tuple[List[Candidate], List[Candidate]]:
    existing = [c for c in cands if c.exists and c.size is not None]
    if not existing:
        return cands[:], []
    smax = max(c.size for c in existing)
    keep, deleted = [], []
    for c in cands:
        if c.exists and c.size is not None:
            if c.size >= min(smax * 0.99, smax - KB10):
                keep.append(c)
            else:
                c.reason_deleted = "size rule"
                deleted.append(c)
        else:
            keep.append(c)
    return keep, deleted


def smart_rule_filter(
    cands: List[Candidate], appear: Dict[str, int], kept: Dict[str, int]
) -> Tuple[List[Candidate], List[Candidate]]:
    """
    Final logic:
    - Only apply when ≥2 directories have appeared ≥5 times.
    - Keep directories that satisfy BOTH:
        A. keep ratio >= 0.95
        B. all other eligible dirs have keep ratio < 0.4
    """
    dirs_in_group = {c.dirkey for c in cands}
    eligible = [d for d in dirs_in_group if appear.get(d, 0) >= 5]
    if len(eligible) < 2:
        return cands[:], []

    def ratio(d: str) -> float:
        a = appear.get(d, 0)
        k = kept.get(d, 0)
        return (k / a) if a > 0 else 0.0

    ratios = {d: ratio(d) for d in eligible}

    keep_dirs = []
    for d in eligible:
        r = ratios[d]
        others = [ratios[o] for o in eligible if o != d]
        if r >= 0.95 and all(o < 0.4 for o in others):
            keep_dirs.append(d)

    if not keep_dirs:
        return cands[:], []

    keep, deleted = [], []
    for c in cands:
        if c.dirkey in eligible and c.dirkey not in keep_dirs:
            c.reason_deleted = "smart rule"
            deleted.append(c)
        else:
            keep.append(c)
    return keep, deleted


class PersistentChooser:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.selected_index = None

        self.frame = tk.Frame(root)
        self.frame.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(self.frame)
        self.scrollbar = ttk.Scrollbar(self.frame, orient="vertical", command=self.canvas.yview)
        self.scrollable_frame = tk.Frame(self.canvas)

        self.scrollable_frame.bind(
            "<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        self.info_label = tk.Label(
            self.root,
            text="Press 1–9 to select, 0 to keep all. Press ESC to skip.",
            font=("Arial", 11),
        )
        self.info_label.pack(side="bottom", pady=6)

        self.root.bind("<Key>", self.on_key)

    def show_group(self, items: List[Candidate]):
        for widget in self.scrollable_frame.winfo_children():
            widget.destroy()

        for idx, c in enumerate(items):
            box = tk.Frame(self.scrollable_frame, bd=1, relief="solid", padx=10, pady=6)
            box.pack(fill="x", padx=10, pady=6)

            label_name = tk.Label(
                box,
                text=f"[{idx + 1}] {os.path.basename(c.path)}",
                font=("Arial", 12, "bold"),
                anchor="w",
                justify="left",
                wraplength=950,
            )
            label_path = tk.Label(
                box,
                text=os.path.dirname(c.path),
                font=("Arial", 10),
                anchor="w",
                justify="left",
                wraplength=950,
            )
            label_name.pack(fill="x")
            label_path.pack(fill="x")

        self.root.title("Select file(s) to keep")
        self.selected_index = None
        self.root.update()

        while self.selected_index is None:
            self.root.update_idletasks()
            self.root.update()

        return self.selected_index

    def on_key(self, event):
        ch = event.char
        if ch in "1234567890":
            self.selected_index = int(ch)
        elif event.keysym == "Escape":
            self.selected_index = -1


def choose_files_interactively(
    chooser: PersistentChooser, cands: List[Candidate], appear: Dict[str, int], kept: Dict[str, int]
) -> Tuple[List[Candidate], List[Candidate]]:
    retained, deleted = [], []
    for start in range(0, len(cands), 9):
        page = cands[start:start + 9]
        for c in page:
            appear[c.dirkey] = appear.get(c.dirkey, 0) + 1

        while True:
            pick_idx = chooser.show_group(page)
            if pick_idx == 0 or pick_idx == -1:
                retained.extend(page)
                break
            elif 1 <= pick_idx <= len(page):
                pick = page[pick_idx - 1]
                kept[pick.dirkey] = kept.get(pick.dirkey, 0) + 1
                retained.append(pick)
                for i, c in enumerate(page):
                    if i != (pick_idx - 1):
                        c.reason_deleted = "manual choice"
                        deleted.append(c)
                break
            else:
                messagebox.showwarning("Invalid", "Invalid key. Please select a valid number.")
    return retained, deleted


def main():
    root = tk.Tk()
    root.geometry("1000x700")
    root.withdraw()
    try:
        input_csv = filedialog.askopenfilename(
            title="Select input CSV (comma-separated, base64 paths)",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not input_csv:
            return

        base_dir = os.path.dirname(os.path.abspath(input_csv))
        kept_log_path = os.path.join(base_dir, "kept.csv")
        deleted_log_path = os.path.join(base_dir, "deleted.csv")

        appear_counts: Dict[str, int] = {}
        kept_counts: Dict[str, int] = {}

        groups: List[List[Candidate]] = []
        with open(input_csv, "r", newline="", encoding="utf-8") as f:
            reader = csv.reader(f, delimiter=",")
            for row in reader:
                cands = []
                for cell in row:
                    p = decode_cell(cell)
                    if p is None:
                        continue
                    exists, size = stat_file(p)
                    dirkey = os.path.dirname(os.path.abspath(p))
                    cands.append(
                        Candidate(
                            raw_b64=cell.strip(),
                            path=p,
                            exists=exists,
                            size=size,
                            dirkey=dirkey,
                        )
                    )
                if cands:
                    uniq = {}
                    for c in cands:
                        uniq.setdefault(os.path.abspath(c.path), c)
                    groups.append(list(uniq.values()))

        chooser = PersistentChooser(root)
        root.deiconify()

        kept_rows, deleted_rows = [], []
        for group in groups:
            after_size, del_size = size_rule_filter(group)
            after_smart, del_smart = smart_rule_filter(after_size, appear_counts, kept_counts)
            survivors = after_smart
            if len(survivors) <= 1:
                retained = survivors[:]
                del_choice = []
            else:
                retained, del_choice = choose_files_interactively(chooser, survivors, appear_counts, kept_counts)

            to_delete = del_size + del_smart + del_choice
            for c in to_delete:
                if c.exists:
                    try:
                        os.remove(c.path)
                        deleted_rows.append([c.path, c.reason_deleted or "unknown"])
                    except Exception as e:
                        deleted_rows.append([c.path, f"{c.reason_deleted or 'unknown'} (delete failed: {e})"])
                else:
                    print(f"[Info] Skipped missing file: {c.path}")
            kept_rows.append([c.raw_b64 for c in retained])

        with open(kept_log_path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(kept_rows)
        with open(deleted_log_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["path", "reason"])
            w.writerows(deleted_rows)

        messagebox.showinfo("Done", f"Processing complete.\nLogs saved to:\n{kept_log_path}\n{deleted_log_path}")
    except Exception:
        traceback.print_exc()
        messagebox.showerror("Error", traceback.format_exc())
    finally:
        try:
            root.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()
