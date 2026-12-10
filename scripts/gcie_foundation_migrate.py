"""Explicit development-only maintenance command; stop application writers first."""
import argparse
import shutil
from pathlib import Path
from app.gcie.foundation_gate import DEV_DIR, require_dev_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backup', required=True, type=Path)
    parser.add_argument('--restore-check', required=True, type=Path)
    args = parser.parse_args()
    from app.database import DATABASE_PATH, engine
    require_dev_file(DATABASE_PATH)
    # Keep backups private and on the existing mounted disk, outside served assets.
    root = DEV_DIR / 'gcie-backups'
    root.mkdir(mode=0o700, exist_ok=True)
    if root.resolve() != root or root.stat().st_mode & 0o077:
        raise RuntimeError('Private backup directory required')
    backup, restored = args.backup.absolute(), args.restore_check.absolute()
    if any(p.parent.resolve() != root or p.exists() for p in (backup,restored)) or backup==restored:
        raise RuntimeError('Use two distinct unused backup paths in the private directory')
    if shutil.disk_usage(root).free < 3*DATABASE_PATH.stat().st_size + 16*1024*1024:
        raise RuntimeError('Insufficient free space for backup and restore test')
    from app import models
    from app.gcie import models as gcie_models
    from app.gcie.foundation_migration import migrate, restore_to_new_file, verify_foundation
    result = migrate(DATABASE_PATH, backup)
    if result == 'installed':
        restore_to_new_file(backup, restored)
    verify_foundation(engine)
    engine.dispose()
    print('GCIE migration:', result)
    if result == 'already_installed':
        print('No new backup created; restore acceptance must reference prior verified backup.')


if __name__ == '__main__':
    main()
