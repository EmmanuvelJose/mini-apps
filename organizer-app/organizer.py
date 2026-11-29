"""File organizer: sorts the files in a folder into subfolders by type.

Usage:
    python organizer.py ~/Downloads --dry-run   # preview only, nothing moves
    python organizer.py ~/Downloads             # actually organize
    python organizer.py ~/Downloads --undo      # put everything back

Only files directly inside the folder are moved (subfolders are left alone).
"""
import argparse
import json
import os
import shutil

CATEGORIES = {
    "Images":    {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".heic"},
    "Videos":    {".mp4", ".mkv", ".mov", ".avi", ".wmv", ".webm"},
    "Audio":     {".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".ppt", ".pptx", ".md"},
    "Sheets":    {".xls", ".xlsx", ".csv", ".ods"},
    "Archives":  {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Code":      {".py", ".js", ".html", ".css", ".java", ".c", ".cpp", ".json", ".sql"},
    "Installers": {".exe", ".msi", ".dmg", ".pkg", ".deb", ".apk"},
}
OTHER = "Other"
LOG_NAME = ".organizer_log.json"  # remembers moves so they can be undone


def category_for(filename):
    """Return the folder name for a file, based on its extension."""
    ext = os.path.splitext(filename)[1].lower()
    for category, extensions in CATEGORIES.items():
        if ext in extensions:
            return category
    return OTHER


def unique_path(path):
    """If `path` already exists, add (1), (2), ... so nothing is overwritten."""
    base, ext = os.path.splitext(path)
    counter = 1
    while os.path.exists(path):
        path = f"{base} ({counter}){ext}"
        counter += 1
    return path


def organize(folder, dry_run=False):
    moves = []  # list of (original_path, new_path)
    for name in sorted(os.listdir(folder)):
        source = os.path.join(folder, name)
        if not os.path.isfile(source):   # skip subfolders
            continue
        if name.startswith("."):         # skip hidden files (including our log)
            continue
        target_dir = os.path.join(folder, category_for(name))
        target = unique_path(os.path.join(target_dir, name))
        moves.append((source, target))
        print(f"{'[dry run] ' if dry_run else ''}{name}  ->  {os.path.relpath(target, folder)}")
        if not dry_run:
            os.makedirs(target_dir, exist_ok=True)
            shutil.move(source, target)

    if not moves:
        print("Nothing to organize.")
    elif dry_run:
        print(f"\n{len(moves)} file(s) would be moved. Run again without --dry-run to do it.")
    else:
        with open(os.path.join(folder, LOG_NAME), "w") as f:
            json.dump(moves, f)
        print(f"\nMoved {len(moves)} file(s). Use --undo to reverse this.")


def undo(folder):
    log_path = os.path.join(folder, LOG_NAME)
    if not os.path.exists(log_path):
        print("No previous run to undo.")
        return
    with open(log_path) as f:
        moves = json.load(f)
    restored = 0
    for original, moved in reversed(moves):
        if os.path.exists(moved):
            shutil.move(moved, unique_path(original))
            restored += 1
        else:
            print(f"Skipped (no longer there): {moved}")
    # remove category folders we created if they're now empty
    for category in list(CATEGORIES) + [OTHER]:
        path = os.path.join(folder, category)
        if os.path.isdir(path) and not os.listdir(path):
            os.rmdir(path)
    os.remove(log_path)
    print(f"Restored {restored} file(s).")


def main():
    parser = argparse.ArgumentParser(description="Sort files in a folder by type.")
    parser.add_argument("folder", help="folder to organize")
    parser.add_argument("--dry-run", action="store_true", help="show what would happen")
    parser.add_argument("--undo", action="store_true", help="reverse the last run")
    args = parser.parse_args()

    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        parser.error(f"not a folder: {folder}")

    if args.undo:
        undo(folder)
    else:
        organize(folder, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
