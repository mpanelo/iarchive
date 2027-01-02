"""Compatibility imports for standalone cloud research tools."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'cloud-common'))
from cloud_prompts import Cancelled, account_email, confirm, password_prompt, verification_code

__all__ = ['Cancelled', 'account_email', 'confirm', 'password_prompt', 'verification_code']
