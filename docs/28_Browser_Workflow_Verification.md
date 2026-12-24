# 28. Browser Workflow Verification (Phase 7.8)

## Status: Blocked on Chrome Remote Debugging Permission
An isolated QA backend server was started with temporary databases, authentication enabled (`BLOCKMED_AUTH_ENABLED=1`), and an isolated copy of `artifacts/pneumonia-public-v2`:
- **QA URL:** `http://127.0.0.1:8019`
- **QA temp dir:** `C:\Users\HP\AppData\Local\Temp\blockmed_qa_78_4e8815b5`

The `browser` subagent attempted to connect via Chrome DevTools (`list_pages`), which timed out after 1 minute waiting for Chrome's **"Allow remote debugging?"** confirmation dialog (`context deadline exceeded`). Per connection guidelines, it did not spam retries.

## How to Resume
1. In Chrome, approve the **"Allow remote debugging?"** dialog (or check `chrome://inspect/#remote-debugging`).
2. Re-run the browser walkthrough against `http://127.0.0.1:8019` (while the QA server remains running) to capture desktop & mobile screenshots for Model Registry, Model Operations, System health, and Training Center.

*Note: Previous Phase 7.2 browser QA completed successfully before this session (`Training Center`, `System health`, and `375x812` mobile viewport verified without horizontal overflow).*
