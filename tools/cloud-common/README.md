# Shared cloud helpers

Use the locked cloud-probe environment. Follow the imports in
[`downloader.py`](../cloud-archive/downloader.py) and resolve paths from
the script location. See [component boundaries](../../docs/architecture.md#component-boundaries).

| Need | Import and behavior |
| --- | --- |
| Approval | `cloud_prompts.confirm(question)` defaults to No and raises `Cancelled` on decline. |
| Email | `cloud_prompts.account_email()` uses visible input, trims whitespace and cancels on empty input. |
| Password | `cloud_prompts.password_prompt()` uses the shared Win32 dialog or a hidden console fallback. Preserve exact text. |
| Verification | Supply `cloud_prompts.verification_code` as the provider's visible prompt callback. The probe adapter supports `verify_second_factor(service, visible=True)`. |
| Authentication failure | `auth_diagnostics.error_category(error)` supplies a fixed label. Use `sign_in_failure` for a guarded cleanup session with request diagnostics. |
| Session | Use `session_cache.session_cache(smoke, account)` and `CachedService` for both launchers. |

Enter the session context after confirmation and keep it open until the
provider closes. Pass `cached.path` as the cookie directory. Keep network
guards active during authentication. Validate the authenticated account,
any expected account binding, second factor and Photos endpoint before
calling `cached.accept(account_id, fresh=password_requested)` once.
Set `fresh` only when the provider requested a password. Keep transport
guards and approvals specific to each workflow. Never log credentials,
provider errors or verification codes.

Test with temporary sessions and mocked HTTP. See
[archive tests](../cloud-probe/test_archive_workflow.py) and
[session tests](../cloud-probe/test_cleanup_sessions.py).
