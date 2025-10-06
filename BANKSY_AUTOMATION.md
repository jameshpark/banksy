# Banksy Full Automation Guide

## Overview
Complete end-to-end automation for the Banksy workflow with intelligent token management:
- **Smart token verification** - Only refreshes tokens when needed
- **Conditional browser automation** - Skips authentication if tokens are valid
- **Automatic American Express authentication** - When refresh is needed
- **Automatic 2FA code retrieval** - Via Alfred workflow
- **Maven build process** - Always runs
- **Banksy execution** - With your provided arguments

The script intelligently monitors `refresh.py` output and ONLY launches browser automation when tokens actually need refreshing. This means subsequent runs are much faster when tokens are still valid.

## Setup

### 1. Install Dependencies

The automation uses `pipenv` for isolated Python environment management to avoid polluting system Python.

```bash
# pipenv will be auto-installed if not present
# First run will automatically:
# 1. Install pipenv if needed
# 2. Create virtual environment
# 3. Install playwright
# 4. Install chromium browser

# Just run:
./banksy-auto

# Or manually install pipenv first:
pip3 install --user pipenv

# Ensure Maven is installed
brew install maven  # macOS
```

**Note**: The first run will take a few minutes to set up the virtual environment and install dependencies.

### 2. Configure American Express Credentials
Edit `.amex_secrets` file with your credentials:
```bash
# Edit the file
nano .amex_secrets

# Add your credentials:
AMEX_USERNAME=your_actual_username
AMEX_PASSWORD=your_actual_password
```

**Security Note**: The `.amex_secrets` file is:
- Protected with 600 permissions (owner read/write only)
- Added to .gitignore (never committed to version control)
- Required for full automation

### 3. Ensure Alfred Workflow is Set Up
- Alfred 4 must be running
- Your 2FA workflow must be configured
- Workflow should copy 2FA code to clipboard when triggered with "2fa"

## Usage

### Fully Automated (Default)
```bash
# Run with full automation (credentials + 2FA via Alfred)
./banksy-auto

# With banksy arguments
./banksy-auto process-transactions --date 2024-01-01
./banksy-auto [any banksy arguments]
```

### Manual 2FA Mode
```bash
# Disable Alfred automation (manual 2FA entry)
./banksy-auto --no-alfred [banksy arguments]
```

## How It Works

### Smart Token Refresh Logic:
The automation intelligently determines if token refresh is needed:
- Runs `refresh.py` which checks ALL `enrollment*.json` files
- For each enrollment, verifies if the access token is valid
- **If token is valid**: Skips that enrollment (no browser needed)
- **If token is invalid**: Starts server and triggers browser automation for that enrollment only

### Complete Automation Flow (When Token Refresh Needed):
1. **Check**: Runs `refresh.py` to verify all enrollment tokens
2. **Monitor**: Watches stdout for "http://localhost:8000/index.html"
3. **Conditional Auth**: ONLY if server URL appears:
   - Opens browser to `http://localhost:8000/index.html`
   - Clicks "Connect to your bank" button
   - Automatically enters Amex credentials from `.amex_secrets`
   - Submits login form
   - Detects and handles 2FA:
     - Waits 3 seconds for SMS
     - Triggers Alfred workflow
     - Enters code automatically
   - Waits for authentication to complete
4. **Wait**: Ensures `refresh.py` completes fully
5. **Build**: Runs `mvn clean package`
6. **Execute**: Runs `./banksy` with provided arguments

### When Tokens Are Valid:
If all tokens are valid, the script:
1. Detects "is valid. No further action required" in logs
2. Skips browser automation entirely
3. Proceeds directly to Maven build and banksy execution

### Automatic Field Detection

The script automatically detects and fills:

**Username Fields** (searches for):
- `input[type="text"][name*="user"]`
- `input[type="email"]`
- `#username`, `#email`, `#userid`
- And 10+ other common patterns

**Password Fields** (searches for):
- `input[type="password"]`
- `input[name*="pass"]`
- `#password`
- And other common patterns

**2FA Fields** (searches for):
- `input[placeholder*="code"]`
- `input[maxlength="6"]`
- `#code`, `#otp`
- And 12+ other common patterns

## Troubleshooting

### Virtual Environment Issues
```bash
# Reset the virtual environment
rm -rf Pipfile.lock
pipenv --rm
pipenv install
pipenv run playwright install chromium
```

### Credentials Not Loading
```bash
# Check secrets file exists and has correct format
cat .amex_secrets

# Should show:
AMEX_USERNAME=your_username
AMEX_PASSWORD=your_password
```

### Alfred Not Working
```bash
# Run without Alfred automation
./banksy-auto --no-alfred

# Check Alfred is running
ps aux | grep "Alfred 4"
```

### Browser Automation Issues
```bash
# Reinstall Playwright browsers in virtual environment
pipenv run playwright install chromium

# Run with visible browser (already default)
# The browser window will show what's happening
```

### Server Port Already in Use
```bash
# Check what's using port 8000
lsof -i :8000

# Kill the process if needed
kill -9 [PID]
```

## Files

- `banksy-auto` - Main entry point (shell wrapper with pipenv integration)
- `run_banksy_automated.py` - Python automation script
- `.amex_secrets` - Credentials file (create this)
- `Pipfile` - Python dependencies for pipenv
- `Pipfile.lock` - Locked dependency versions (auto-generated, gitignored)
- `BANKSY_AUTOMATION.md` - This documentation

## Security

- Credentials are stored locally in `.amex_secrets`
- File has restricted permissions (600)
- Never committed to version control
- All automation happens locally on your machine

## Full Command Examples

```bash
# Simple run
./banksy-auto

# With date filter
./banksy-auto process-transactions --date 2024-01-01

# Manual 2FA entry
./banksy-auto --no-alfred

# Combine flags
./banksy-auto --no-alfred process-transactions --date 2024-01-01
```