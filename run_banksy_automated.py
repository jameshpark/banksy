#!/usr/bin/env python3
"""
Automated banksy runner that handles the entire workflow:
1. Runs teller refresh.py
2. Automates browser interaction for Amex login
3. Handles 2FA code entry
4. Builds with Maven
5. Runs banksy command
"""

import json
import os
import subprocess
import sys
import time
import threading
import signal
import re
import queue
from pathlib import Path

# Check for required dependencies
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("Error: playwright is not installed.")
    print("Please run: pip install playwright && playwright install chromium")
    sys.exit(1)

class BanksyAutomation:
    def __init__(self, use_alfred_2fa=True):
        self.refresh_process = None
        self.base_dir = Path(__file__).parent.absolute()
        self.teller_dir = self.base_dir / "teller"
        self.use_alfred_2fa = use_alfred_2fa
        self.amex_username = None
        self.amex_password = None
        self.message_queue = queue.Queue()
        self.monitor_complete = threading.Event()
        self.load_credentials()

    def load_credentials(self):
        """Load American Express credentials from secrets file"""
        secrets_file = self.base_dir / ".amex_secrets"

        if not secrets_file.exists():
            print("⚠️  Warning: .amex_secrets file not found")
            print("Please create .amex_secrets with your credentials:")
            print("  AMEX_USERNAME=your_username")
            print("  AMEX_PASSWORD=your_password")
            return

        try:
            with open(secrets_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line.startswith('#') or not line:
                        continue
                    if '=' in line:
                        key, value = line.split('=', 1)
                        key = key.strip()
                        value = value.strip()

                        if key == 'AMEX_USERNAME':
                            self.amex_username = value
                        elif key == 'AMEX_PASSWORD':
                            self.amex_password = value

            if self.amex_username and self.amex_password:
                if self.amex_username != 'your_username_here':
                    print("✅ Credentials loaded from .amex_secrets")
                else:
                    print("⚠️  Please update .amex_secrets with your actual credentials")
            else:
                print("⚠️  Credentials not found in .amex_secrets")

        except Exception as e:
            print(f"⚠️  Error loading credentials: {e}")

    def run_refresh_and_monitor(self):
        """
        Run refresh.py and monitor its output. Handle browser automation if needed.
        Returns True if browser auth was needed, False otherwise.
        """
        print("🔄 Starting Teller refresh process...")

        # Change to teller directory
        current_dir = os.getcwd()
        os.chdir(self.teller_dir)
        print(f"Working directory: {os.getcwd()}")

        # Check if refresh.py exists
        if not os.path.exists("refresh.py"):
            print(f"❌ refresh.py not found in {os.getcwd()}")
            os.chdir(current_dir)
            return False

        # Start refresh.py with unbuffered output
        python_cmd = "python3"
        env = os.environ.copy()
        env['PYTHONUNBUFFERED'] = '1'

        print(f"Running: {python_cmd} refresh.py")

        self.refresh_process = subprocess.Popen(
            [python_cmd, "-u", "refresh.py"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=0,
            universal_newlines=True,
            env=env
        )

        # Start monitoring thread
        monitor_thread = threading.Thread(target=self.monitor_refresh_output)
        monitor_thread.daemon = True
        monitor_thread.start()
        print("📡 Monitoring refresh.py output...")

        browser_auth_needed = False
        browser_auth_done = False

        # Main loop to handle messages and browser automation
        while True:
            # Check if refresh.py has exited
            poll_result = self.refresh_process.poll()
            if poll_result is not None:
                print(f"✅ refresh.py completed with exit code: {poll_result}")
                break

            # Check for messages from monitor thread
            try:
                msg = self.message_queue.get(timeout=0.1)

                if msg == "NEEDS_BROWSER":
                    if not browser_auth_done:
                        browser_auth_needed = True
                        # Don't print here, automate_browser_interaction will print its own message

                        # Run browser automation in main thread
                        if self.automate_browser_interaction():
                            print("✅ Browser authentication completed")
                            browser_auth_done = True
                        else:
                            print("❌ Browser authentication failed")
                            # Even if it fails, don't retry
                            browser_auth_done = True

                elif msg == "TOKEN_VALID":
                    print("✅ Token is valid - no authentication needed")

                elif msg == "MONITOR_COMPLETE":
                    # Monitor thread has finished
                    break

            except queue.Empty:
                # No message, continue
                pass

        # Wait for monitor thread to complete
        self.monitor_complete.wait(timeout=5)

        # Wait for refresh.py to complete if it hasn't already
        if self.refresh_process.poll() is None:
            print("⏳ Waiting for refresh.py to complete...")
            try:
                self.refresh_process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                print("⚠️ refresh.py didn't complete, terminating...")
                self.refresh_process.terminate()
                try:
                    self.refresh_process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.refresh_process.kill()

        # Return to original directory
        os.chdir(current_dir)
        return browser_auth_needed

    def monitor_refresh_output(self):
        """Monitor refresh.py output and send messages to main thread via queue"""
        def monitor_stream(stream, prefix):
            try:
                while True:
                    line = stream.readline()
                    if not line:
                        break

                    line = line.strip()
                    if line:  # Only print non-empty lines
                        print(f"[{prefix}] {line}", flush=True)

                        # Check if server is being started (token refresh needed)
                        if "http://localhost:8000/index.html" in line or "http://localhost:8000" in line:
                            print("🔍 Detected URL - token refresh needed!")
                            self.message_queue.put("NEEDS_BROWSER")
                            # Give server time to be ready
                            time.sleep(2)

                        # Check if token is valid (no refresh needed)
                        elif "is valid. No further action required" in line:
                            self.message_queue.put("TOKEN_VALID")

                        # Check various refresh.py messages
                        elif "Refreshing" in line:
                            print(f"📋 {line}")
                        elif "Access token" in line and "is valid" in line:
                            print(f"✓ {line}")
                        elif "Serving" in line and "on" in line:
                            print(f"🌐 {line}")

            except Exception as e:
                print(f"Error monitoring {prefix}: {e}")

        # Monitor both stdout and stderr in separate threads
        stdout_thread = threading.Thread(target=monitor_stream, args=(self.refresh_process.stdout, "refresh.py"))
        stderr_thread = threading.Thread(target=monitor_stream, args=(self.refresh_process.stderr, "stderr"))

        stdout_thread.daemon = True
        stderr_thread.daemon = True

        stdout_thread.start()
        stderr_thread.start()

        # Wait for both threads
        stdout_thread.join()
        stderr_thread.join()

        # Signal that monitoring is complete
        self.message_queue.put("MONITOR_COMPLETE")
        self.monitor_complete.set()

    def get_2fa_code_from_alfred(self, max_attempts=3):
        """Use Alfred workflow to retrieve 2FA code from Messages"""
        print("🔑 Retrieving 2FA code via Alfred workflow...")

        for attempt in range(max_attempts):
            try:
                # Method 1: Try using Alfred's external trigger (if your workflow supports it)
                # This requires setting up an external trigger in your 2FA workflow
                # Uncomment if you have an external trigger configured:
                # applescript = '''
                # tell application id "com.runningwithcrayons.Alfred" to run trigger "get2fa" in workflow "your.workflow.id" with argument ""
                # '''
                
                # Method 2: Use Alfred's search and keystroke automation
                # First, clear the clipboard to ensure we get fresh content
                clear_clipboard = '''
                set the clipboard to ""
                '''
                subprocess.run(['osascript', '-e', clear_clipboard], capture_output=True)
                
                # Now trigger Alfred and run the 2FA workflow
                applescript = '''
                tell application "Alfred 5"
                    activate
                end tell
                delay 0.5
                tell application "System Events"
                    -- Trigger Alfred's search
                    key code 49 using {command down}  -- Cmd+Space (or your Alfred hotkey)
                    delay 0.5
                    -- Type the 2FA workflow keyword
                    keystroke "2fa"
                    delay 1.0
                    -- Press Enter to run the workflow
                    key code 36
                    delay 2.0  -- Wait for workflow to complete and copy to clipboard
                end tell
                
                -- Get the clipboard content
                try
                    set clipContent to the clipboard as string
                    return clipContent
                on error
                    return ""
                end try
                '''

                # Execute AppleScript
                result = subprocess.run(
                    ['osascript', '-e', applescript],
                    capture_output=True,
                    text=True,
                    timeout=5
                )

                if result.returncode == 0:
                    clipboard_content = result.stdout.strip()

                    # Debug: Show what we got from clipboard
                    if clipboard_content:
                        print(f"📋 Clipboard content: {clipboard_content[:100]}")

                    # Extract 6-digit code from clipboard
                    # Try to find a 6-digit number
                    match = re.search(r'\b(\d{6})\b', clipboard_content)
                    if match:
                        code = match.group(1)
                        print(f"✅ Found 2FA code: {code}")
                        return code
                    elif clipboard_content:
                        # If no 6-digit code found but clipboard has content,
                        # it might be in a different format
                        print(f"⚠️  No 6-digit code found in clipboard content")
                        # Try to extract any sequence of 6 digits
                        digits_only = re.sub(r'\D', '', clipboard_content)
                        if len(digits_only) >= 6:
                            code = digits_only[:6]
                            print(f"✅ Extracted 2FA code: {code}")
                            return code
                    else:
                        print("⚠️  Clipboard is empty - workflow may not have completed")
                else:
                    print(f"⚠️  AppleScript error: {result.stderr}")

                if attempt < max_attempts - 1:
                    print(f"Retrying... (attempt {attempt + 2}/{max_attempts})")
                    time.sleep(2)

            except subprocess.TimeoutExpired:
                print("⚠️  AppleScript timed out")
            except Exception as e:
                print(f"⚠️  Error retrieving 2FA code: {e}")

        return None

    def automate_browser_interaction(self):
        """Use Playwright to automate the browser interaction"""
        print("\n🌐 Launching browser for authentication...")

        with sync_playwright() as p:
            # Launch browser
            browser = p.chromium.launch(headless=False)  # Set to False so user can see and interact
            context = browser.new_context()
            page = context.new_page()

            try:
                # Navigate to the local server
                print("📍 Navigating to http://localhost:8000/index.html")
                page.goto("http://localhost:8000/index.html")

                # Wait for the page to load
                page.wait_for_load_state('networkidle')

                # Click the "Connect to your bank" button
                print("🔗 Clicking 'Connect to your bank' button...")
                page.click("#teller-connect")

                # Wait for Teller Connect iframe to load
                print("⏳ Waiting for Teller Connect modal to load...")
                page.wait_for_timeout(3000)

                # Check if there's a Teller iframe
                frames = page.frames
                print(f"📋 Found {len(frames)} frames on page")

                teller_frame = None
                for frame in frames:
                    if 'teller.io' in frame.url:
                        teller_frame = frame
                        print(f"✅ Found Teller iframe: {frame.url}")
                        break

                print("\n" + "="*60)
                print("🤖 FULLY AUTOMATED AUTHENTICATION")
                print("="*60)

                # First, we need to click the blue "Connect" button in the Teller modal
                print("🔍 Looking for Teller Connect button in modal...")

                # Try to find and click the Connect button in the modal
                connect_button_clicked = False

                # The Connect button might be in the Teller iframe
                search_contexts = []
                if teller_frame:
                    search_contexts.append(('Teller iframe', teller_frame))
                search_contexts.append(('Main page', page))

                # Find and click the blue Connect button in the Teller modal
                for context_name, context_page in search_contexts:
                    if connect_button_clicked:
                        break

                    print(f"🔍 Searching for Connect button in {context_name}...")

                    try:
                        # Wait for content to load
                        context_page.wait_for_timeout(1000)

                        # Simple selectors for Connect button
                        connect_selectors = [
                            'button:has-text("Connect")',
                            'button:text("Connect")',
                            'button',  # Check all buttons
                        ]

                        for selector in connect_selectors:
                            try:
                                buttons = context_page.locator(selector).all()
                                print(f"  Found {len(buttons)} buttons with selector '{selector}'")

                                for button in buttons:
                                    button_text = button.text_content().strip()
                                    # Look for a button that says just "Connect" (not "Connect to your bank")
                                    if button_text == "Connect" and button.is_visible() and button.is_enabled():
                                        print(f"  ✅ Found Connect button in {context_name}!")
                                        button.click()
                                        connect_button_clicked = True
                                        print("  ✅ Clicked Connect button successfully")
                                        page.wait_for_timeout(2000)
                                        break

                                if connect_button_clicked:
                                    break

                            except Exception as e:
                                print(f"  ⚠️ Error with selector {selector}: {e}")
                                continue

                        # If still not found in this context, try JavaScript
                        if not connect_button_clicked and context_name == 'Teller iframe':
                            print(f"  🔧 Trying JavaScript in {context_name}...")
                            try:
                                result = context_page.evaluate("""
                                    () => {
                                        const buttons = Array.from(document.querySelectorAll('button'));
                                        const connectButton = buttons.find(btn =>
                                            btn.textContent.trim() === 'Connect' &&
                                            !btn.disabled
                                        );
                                        if (connectButton) {
                                            connectButton.click();
                                            return 'Clicked';
                                        }
                                        return 'Not found';
                                    }
                                """)
                                if result == 'Clicked':
                                    connect_button_clicked = True
                                    print(f"  ✅ Clicked Connect button with JavaScript in {context_name}")
                                    page.wait_for_timeout(2000)
                            except Exception as e:
                                print(f"  ⚠️ JavaScript failed in {context_name}: {e}")

                    except Exception as e:
                        print(f"⚠️ Error searching in {context_name}: {e}")

                if not connect_button_clicked:
                    print("⚠️ Could not find Connect button, trying to continue anyway...")

                # Now wait for the actual bank login page to appear
                if connect_button_clicked:
                    print("⏳ Waiting for bank login page to load...")
                    # Give more time for the page to load after clicking Connect
                    page.wait_for_timeout(3000)

                    # Check if we navigated to a new page or iframe
                    print(f"📍 Current URL: {page.url}")
                    print(f"📄 Number of pages open: {len(context.pages)}")

                print("🔄 Looking for credential fields...")
                print("="*60 + "\n")

                # Monitor for username/password fields and fill them automatically
                credentials_filled = False
                max_wait_for_fields = 30  # 30 seconds to find fields
                start_time = time.time()

                while not credentials_filled and (time.time() - start_time) < max_wait_for_fields:
                    try:
                        # Check the active page (could be popup or iframe)
                        active_page = context.pages[-1] if len(context.pages) > 1 else page

                        # Check for iframes (Teller often uses iframes)
                        frames = active_page.frames
                        print(f"🔍 Checking {len(frames)} frames for login fields...")

                        # Check main page and all iframes
                        pages_to_check = [active_page] + frames

                        for check_page in pages_to_check:
                            if credentials_filled:
                                break

                            try:
                                # Debug info
                                if check_page != active_page:
                                    print(f"📋 Checking iframe: {check_page.url}")

                                # Common selectors for username fields
                                username_selectors = [
                                    # Specific Teller/Amex selectors
                                    'input[placeholder="User ID"]',
                                    'input[aria-label="User ID"]',
                                    'input[name="userId"]',
                                    'input[name="UserID"]',
                                    'input[name="username"]',
                                    # Generic selectors
                                    'input[type="text"][name*="user" i]',
                                    'input[type="text"][name*="email" i]',
                                    'input[type="text"][name*="login" i]',
                                    'input[type="email"]',
                                    'input[type="text"][id*="user" i]',
                                    'input[type="text"][id*="email" i]',
                                    'input[type="text"][placeholder*="user" i]',
                                    'input[type="text"][placeholder*="email" i]',
                                    'input[type="text"][aria-label*="user" i]',
                                    'input[type="text"][aria-label*="email" i]',
                                    '#username',
                                    '#email',
                                    '#userid',
                                    'input[type="text"]:not([type="password"])'  # Generic text field
                                ]

                                # Common selectors for password fields
                                password_selectors = [
                                    # Specific Teller/Amex selectors
                                    'input[placeholder="Password"]',
                                    'input[aria-label="Password"]',
                                    'input[name="password"]',
                                    'input[name="Password"]',
                                    # Generic selectors
                                    'input[type="password"]',
                                    'input[name*="pass" i]',
                                    'input[name*="pwd" i]',
                                    'input[id*="pass" i]',
                                    'input[id*="pwd" i]',
                                    '#password',
                                    '#pass'
                                ]

                                username_field = None
                                password_field = None

                                # Try to find username field in this page/frame
                                for selector in username_selectors:
                                    try:
                                        # Check if element exists and is visible
                                        elements = check_page.locator(selector).all()
                                        if elements:
                                            for elem in elements:
                                                if elem.is_visible():
                                                    username_field = selector
                                                    print(f"🔍 Found username field: {selector}")
                                                    break
                                            if username_field:
                                                break
                                    except:
                                        pass

                                # Try to find password field in this page/frame
                                for selector in password_selectors:
                                    try:
                                        # Check if element exists and is visible
                                        elements = check_page.locator(selector).all()
                                        if elements:
                                            for elem in elements:
                                                if elem.is_visible():
                                                    password_field = selector
                                                    print(f"🔍 Found password field: {selector}")
                                                    break
                                            if password_field:
                                                break
                                    except:
                                        pass
                                
                                # If no fields found with specific selectors, try generic approach
                                if not username_field or not password_field:
                                    try:
                                        print("🔍 Trying generic field detection...")
                                        # Find all visible input fields
                                        all_inputs = check_page.locator('input:visible').all()
                                        print(f"  Found {len(all_inputs)} visible input fields")
                                        
                                        text_inputs = []
                                        password_inputs = []
                                        
                                        for inp in all_inputs:
                                            try:
                                                input_type = inp.get_attribute('type')
                                                if input_type == 'password':
                                                    password_inputs.append(inp)
                                                elif input_type in ['text', 'email', None]:  # None is often text
                                                    text_inputs.append(inp)
                                            except:
                                                pass
                                        
                                        # Use the first visible text field as username and first password field
                                        if text_inputs and not username_field:
                                            username_field = text_inputs[0]
                                            print("🔍 Found username field (generic text input)")
                                        
                                        if password_inputs and not password_field:
                                            password_field = password_inputs[0]
                                            print("🔍 Found password field (generic password input)")
                                            
                                    except Exception as e:
                                        print(f"⚠️ Generic field detection failed: {e}")

                                # If we found both fields, fill them
                                if (username_field or password_field) and self.amex_username and self.amex_password:
                                    print("📝 Entering American Express credentials...")

                                    try:
                                        # Handle both selector strings and element objects
                                        if username_field:
                                            if isinstance(username_field, str):
                                                # It's a selector string
                                                check_page.fill(username_field, "")
                                                check_page.type(username_field, self.amex_username, delay=50)
                                            else:
                                                # It's an element object
                                                username_field.fill("")
                                                username_field.type(self.amex_username, delay=50)
                                        
                                        if password_field:
                                            if isinstance(password_field, str):
                                                # It's a selector string
                                                check_page.fill(password_field, "")
                                                check_page.type(password_field, self.amex_password, delay=50)
                                            else:
                                                # It's an element object
                                                password_field.fill("")
                                                password_field.type(self.amex_password, delay=50)
                                        
                                        print("✅ Credentials entered")
                                        credentials_filled = True
                                        
                                    except Exception as e:
                                        print(f"⚠️ Error filling fields, trying JavaScript: {e}")
                                        # Try JavaScript as fallback
                                        try:
                                            js_result = check_page.evaluate(f"""
                                                () => {{
                                                    // Find any visible text and password inputs
                                                    const textInputs = Array.from(document.querySelectorAll('input[type="text"]:not([type="password"]), input[type="email"], input:not([type])'))
                                                        .filter(el => el.offsetWidth > 0 && el.offsetHeight > 0);
                                                    const passwordInputs = Array.from(document.querySelectorAll('input[type="password"]'))
                                                        .filter(el => el.offsetWidth > 0 && el.offsetHeight > 0);
                                                    
                                                    if (textInputs.length > 0 && passwordInputs.length > 0) {{
                                                        // Fill first visible text input with username
                                                        textInputs[0].value = '{self.amex_username}';
                                                        textInputs[0].dispatchEvent(new Event('input', {{ bubbles: true }}));
                                                        textInputs[0].dispatchEvent(new Event('change', {{ bubbles: true }}));
                                                        
                                                        // Fill first visible password input
                                                        passwordInputs[0].value = '{self.amex_password}';
                                                        passwordInputs[0].dispatchEvent(new Event('input', {{ bubbles: true }}));
                                                        passwordInputs[0].dispatchEvent(new Event('change', {{ bubbles: true }}));
                                                        
                                                        return 'Filled via JavaScript';
                                                    }}
                                                    return 'Fields not found';
                                                }}
                                            """)
                                            if js_result == 'Filled via JavaScript':
                                                print("✅ Credentials entered via JavaScript")
                                                credentials_filled = True
                                            else:
                                                print(f"⚠️ JavaScript fill failed: {js_result}")
                                        except Exception as js_e:
                                            print(f"⚠️ JavaScript fallback failed: {js_e}")

                                    # Look for submit/continue button - but only if we just filled credentials
                                    if credentials_filled:
                                        submit_selectors = [
                                            'button:has-text("Next")',  # Teller uses "Next" button
                                            'button:has-text("Continue")',
                                            'button[type="submit"]',
                                            'button:has-text("Sign in")',
                                            'button:has-text("Sign In")',
                                            'button:has-text("Log in")',
                                            'button:has-text("Log In")',
                                            'button:has-text("Login")',
                                            'input[type="submit"]',
                                            'button[class*="submit" i]',
                                            'button[class*="login" i]'
                                        ]

                                        submit_clicked = False
                                        for submit_selector in submit_selectors:
                                            try:
                                                if check_page.is_visible(submit_selector, timeout=100):
                                                    print(f"🔘 Clicking submit: {submit_selector}")
                                                    check_page.click(submit_selector)
                                                    submit_clicked = True
                                                    print("✅ Credentials submitted!")
                                                    break
                                            except:
                                                pass

                                        if not submit_clicked and password_field:
                                            # If no submit button found, try pressing Enter on password field
                                            print("⏎ Pressing Enter to submit...")
                                            try:
                                                if isinstance(password_field, str):
                                                    check_page.press(password_field, "Enter")
                                                else:
                                                    password_field.press("Enter")
                                                print("✅ Submitted via Enter key")
                                            except Exception as e:
                                                print(f"⚠️ Could not submit: {e}")
                                        credentials_filled = True
                                        print("✅ Credentials submitted via Enter key!")

                            except Exception as e:
                                if check_page != active_page:
                                    print(f"⚠️ Error checking iframe: {e}")
                                pass  # Continue checking other frames

                    except Exception as e:
                        pass  # Keep trying

                    if not credentials_filled:
                        time.sleep(1)

                if not credentials_filled:
                    print("⚠️  Could not automatically fill credentials")
                    print("Please enter them manually")

                # First, handle 2FA delivery method selection screen
                print("\n🔄 Looking for 2FA delivery method selection...")

                # Wait a moment for the next screen to load
                page.wait_for_timeout(2000)

                # Check for 2FA delivery method selection
                delivery_method_selected = False
                max_wait_delivery = 15  # 15 seconds to find delivery method screen
                delivery_start_time = time.time()

                while not delivery_method_selected and (time.time() - delivery_start_time) < max_wait_delivery:
                    try:
                        # Check the active page and all iframes
                        active_page = context.pages[-1] if len(context.pages) > 1 else page
                        frames = active_page.frames
                        pages_to_check = [active_page] + frames

                        for check_page in pages_to_check:
                            if delivery_method_selected:
                                break

                            try:
                                # Look for the TEXT radio button or similar selection
                                text_option_selectors = [
                                    'input[type="radio"][value="TEXT"]',
                                    'input[type="radio"][value="SMS"]',
                                    'input[type="radio"][value="sms"]',
                                    'label:has-text("TEXT")',
                                    'label:has-text("Text")',
                                    'div:has-text("TEXT"):has(input[type="radio"])',
                                    # Try to find radio buttons and check if TEXT is nearby
                                    'input[type="radio"]'
                                ]

                                for selector in text_option_selectors:
                                    try:
                                        elements = check_page.locator(selector).all()
                                        if elements:
                                            for elem in elements:
                                                if elem.is_visible():
                                                    # For generic radio buttons, check if TEXT is nearby
                                                    if selector == 'input[type="radio"]':
                                                        # Get the parent element and check for TEXT label
                                                        parent = elem.locator('..').first
                                                        parent_text = parent.text_content() if parent else ""
                                                        if "TEXT" in parent_text or "*****" in parent_text:
                                                            print(f"📱 Found TEXT delivery option (radio button)")
                                                            elem.click()
                                                            delivery_method_selected = True
                                                        else:
                                                            continue
                                                    else:
                                                        print(f"📱 Found TEXT delivery option: {selector}")
                                                        elem.click()
                                                        delivery_method_selected = True

                                                    if delivery_method_selected:
                                                        print("✅ Selected TEXT delivery method")

                                                        # Wait a moment then click Next
                                                        check_page.wait_for_timeout(500)

                                                        # Look for Next button
                                                        next_selectors = [
                                                            'button:has-text("Next")',
                                                            'button:has-text("Continue")',
                                                            'button[type="submit"]',
                                                            'button'  # Any button if others fail
                                                        ]

                                                        for next_sel in next_selectors:
                                                            try:
                                                                if next_sel == 'button':
                                                                    # Find all buttons and look for one with Next
                                                                    buttons = check_page.locator(next_sel).all()
                                                                    for btn in buttons:
                                                                        if btn.is_visible() and btn.is_enabled():
                                                                            btn_text = btn.text_content()
                                                                            if "Next" in btn_text or "Continue" in btn_text:
                                                                                print(f"🔘 Clicking {btn_text} button")
                                                                                btn.click()
                                                                                print("✅ Clicked Next to proceed with 2FA")
                                                                                break
                                                                else:
                                                                    if check_page.is_visible(next_sel, timeout=100):
                                                                        print(f"🔘 Clicking Next: {next_sel}")
                                                                        check_page.click(next_sel)
                                                                        print("✅ Clicked Next to proceed with 2FA")
                                                                        break
                                                            except:
                                                                pass

                                                        break
                                            if delivery_method_selected:
                                                break
                                    except:
                                        pass

                            except Exception as e:
                                pass

                    except Exception as e:
                        pass

                    if not delivery_method_selected:
                        time.sleep(0.5)

                if delivery_method_selected:
                    print("✅ 2FA delivery method selected, waiting for code entry screen...")
                    # Give time for SMS to be sent
                    print("⏳ Waiting 5 seconds for SMS to be sent...")
                    time.sleep(5)
                else:
                    print("ℹ️ No delivery method screen found, might be going directly to 2FA code entry")

                # Now wait for 2FA field
                print("\n⏳ Waiting for 2FA code entry prompt...")

                # Wait for the enrollment to complete
                # We'll monitor for 2FA field and handle it automatically
                enrollment_complete = False
                timeout = 300  # 5 minutes timeout
                auth_start_time = time.time()
                two_fa_handled = False

                while not enrollment_complete and (time.time() - auth_start_time) < timeout:
                    try:
                        # Try to interact with the current active page
                        active_page = context.pages[-1] if len(context.pages) > 1 else page

                        # If auto-2FA is enabled, look for 2FA input field
                        if self.use_alfred_2fa and not two_fa_handled:
                            # Check for common 2FA input field patterns
                            # These are common selectors for 2FA fields
                            two_fa_selectors = [
                                # Specific Teller selectors based on screenshot
                                'input[placeholder="Security Code"]',
                                'input[aria-label="Security Code"]',
                                'input[name="securityCode"]',
                                'input[name="SecurityCode"]',
                                'input[name="code"]',
                                # Generic selectors
                                'input[type="text"][placeholder*="code" i]',
                                'input[type="text"][placeholder*="security" i]',
                                'input[type="text"][placeholder*="verification" i]',
                                'input[type="text"][placeholder*="2fa" i]',
                                'input[type="tel"][placeholder*="code" i]',
                                'input[name*="code" i]',
                                'input[name*="otp" i]',
                                'input[name*="verification" i]',
                                'input[aria-label*="code" i]',
                                'input[aria-label*="security" i]',
                                'input[aria-label*="verification" i]',
                                '#code',
                                '#otp',
                                '#verification-code',
                                'input[maxlength="6"]',  # Common for 6-digit codes
                                'input[pattern="[0-9]{6}"]'  # Pattern for 6 digits
                            ]
                            
                            # Check all frames including iframes
                            frames = active_page.frames
                            pages_to_check = [active_page] + frames
                            
                            for check_page in pages_to_check:
                                if two_fa_handled:
                                    break
                                    
                                # Debug which page we're checking
                                if check_page != active_page:
                                    print(f"🔍 Checking iframe for 2FA field: {check_page.url}")
                                
                                for selector in two_fa_selectors:
                                    try:
                                        # Check if the 2FA field is visible
                                        elements = check_page.locator(selector).all()
                                        if elements:
                                            for elem in elements:
                                                if elem.is_visible():
                                                    print(f"\n🔍 Found 2FA input field: {selector} in {'iframe' if check_page != active_page else 'main page'}")

                                                    # Wait a bit for SMS to arrive
                                                    print("⏳ Waiting 3 seconds for SMS to arrive...")
                                                    time.sleep(3)

                                                    # Get 2FA code from Alfred
                                                    two_fa_code = self.get_2fa_code_from_alfred()

                                                    if two_fa_code:
                                                        print(f"📝 Entering 2FA code: {two_fa_code}")
                                                        # Ensure the field has focus first
                                                        try:
                                                            # Click on the field to ensure it has focus
                                                            elem.click()
                                                            check_page.wait_for_timeout(200)
                                                            # Clear and type the code
                                                            elem.fill("")
                                                            elem.type(two_fa_code, delay=100)
                                                        except:
                                                            # Fallback to using selector on the check_page
                                                            check_page.click(selector)
                                                            check_page.wait_for_timeout(200)
                                                            check_page.fill(selector, "")
                                                            check_page.type(selector, two_fa_code, delay=100)

                                                        # Try to submit - look for submit button in the same context
                                                        submit_selectors = [
                                                            'button:has-text("Next")',  # Based on screenshot
                                                            'button:has-text("Submit")',
                                                            'button:has-text("Verify")',
                                                            'button:has-text("Continue")',
                                                            'button[type="submit"]',
                                                            'input[type="submit"]'
                                                        ]

                                                        submit_clicked = False
                                                        for submit_selector in submit_selectors:
                                                            try:
                                                                if check_page.is_visible(submit_selector, timeout=100):
                                                                    print(f"🔘 Clicking submit button: {submit_selector}")
                                                                    check_page.click(submit_selector)
                                                                    submit_clicked = True
                                                                    break
                                                            except:
                                                                pass

                                                        # If no button found, press Enter
                                                        if not submit_clicked:
                                                            print("⏎ Pressing Enter to submit...")
                                                            try:
                                                                elem.press("Enter")
                                                            except:
                                                                check_page.press(selector, "Enter")

                                                        two_fa_handled = True
                                                        print("✅ 2FA code submitted!")

                                                        # Wait for success screen and click Continue
                                                        print("⏳ Waiting for success screen...")
                                                        check_page.wait_for_timeout(3000)  # Wait for success screen to appear

                                                        # Look for Continue button on success screen
                                                        # Check all frames including main page
                                                        all_pages_to_check = [active_page] + active_page.frames

                                                        continue_clicked = False
                                                        for page_to_check in all_pages_to_check:
                                                            if continue_clicked:
                                                                break

                                                            continue_selectors = [
                                                                'button:has-text("Continue")',
                                                                'button:text("Continue")',
                                                                'button[class*="continue"]',
                                                                'button[class*="primary"]'  # Often Continue buttons have primary class
                                                            ]

                                                            for continue_selector in continue_selectors:
                                                                try:
                                                                    if page_to_check.is_visible(continue_selector, timeout=1000):
                                                                        print(f"🔘 Clicking Continue button on success screen")
                                                                        page_to_check.click(continue_selector)
                                                                        print("✅ Clicked Continue - authentication complete!")
                                                                        continue_clicked = True
                                                                        break
                                                                except:
                                                                    pass

                                                        break
                                                    else:
                                                        print("❌ Could not retrieve 2FA code from Alfred")
                                                        print("Please enter the code manually")
                                                        two_fa_handled = True  # Don't keep trying
                                                        break
                                    except:
                                        pass  # This selector doesn't exist, try next

                                if two_fa_handled:
                                    break  # Exit the selector loop if 2FA was handled

                        # Check if we received the success response
                        # Look for console log or check localStorage
                        result = page.evaluate("""
                            () => {
                                const logs = window.consoleMessages || [];
                                return logs.some(log => log.includes('successfully saved'));
                            }
                        """)

                        # Also check if the server received and saved the enrollment
                        if self.check_enrollment_saved():
                            enrollment_complete = True
                            print("\n✅ Authentication successful! Enrollment data saved.")
                            break

                    except Exception as e:
                        pass  # Page might navigate or change

                    time.sleep(2)

                if not enrollment_complete:
                    print("\n⏱️  Timeout waiting for authentication. Please try again.")
                    return False

                return True

            finally:
                browser.close()

    def check_enrollment_saved(self):
        """Check if enrollment file was updated recently"""
        enrollment_file = self.teller_dir / "enrollment_amex.json"
        if enrollment_file.exists():
            # Check if file was modified in the last 60 seconds
            mtime = enrollment_file.stat().st_mtime
            if time.time() - mtime < 60:
                return True
        return False

    def build_project(self):
        """Run Maven clean package"""
        print("\n🔨 Building project with Maven...")
        os.chdir(self.base_dir)

        result = subprocess.run(
            ["mvn", "clean", "package"],
            capture_output=True,
            text=True
        )

        if result.returncode != 0:
            print("❌ Maven build failed:")
            print(result.stderr)
            return False

        print("✅ Build successful")
        return True

    def run_banksy(self, args):
        """Run the banksy command with provided arguments"""
        print(f"\n💰 Running banksy with args: {' '.join(args)}")
        os.chdir(self.base_dir)

        # Construct the command
        cmd = ["./banksy"] + args

        # Run banksy
        result = subprocess.run(cmd)

        return result.returncode == 0

    def run(self, banksy_args):
        """Main automation workflow"""
        try:
            # Step 1: Run refresh.py and handle authentication if needed
            # This will automatically:
            # - Check all enrollment*.json files
            # - Start server only if tokens are invalid
            # - Trigger browser automation only if needed
            # - Wait for completion
            browser_auth_was_needed = self.run_refresh_and_monitor()

            if browser_auth_was_needed:
                print("\n✅ Token refresh and authentication completed")
            else:
                print("\n✅ All tokens are valid - no refresh needed")

            # Return to base directory
            os.chdir(self.base_dir)

            # Step 2: Build the project
            if not self.build_project():
                print("Build failed")
                return False

            # Step 3: Run banksy
            if not self.run_banksy(banksy_args):
                print("Banksy execution failed")
                return False

            print("\n✨ All steps completed successfully!")
            return True

        except KeyboardInterrupt:
            print("\n\n⚠️  Process interrupted by user")
            # Try to terminate the refresh process if it's still running
            if self.refresh_process and self.refresh_process.poll() is None:
                self.refresh_process.terminate()
                try:
                    self.refresh_process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.refresh_process.kill()
            return False
        except Exception as e:
            print(f"\n❌ Error during automation: {e}")
            return False

def main():
    """Main entry point"""
    # Check for --no-alfred flag
    use_alfred = True
    args = sys.argv[1:]

    if '--no-alfred' in args:
        use_alfred = False
        args.remove('--no-alfred')
        print("ℹ️  Alfred 2FA retrieval disabled")

    # Remaining arguments are for banksy
    banksy_args = args

    print("🚀 Banksy Automation Script")
    print("="*60)
    print(f"Banksy arguments: {banksy_args if banksy_args else '[none provided]'}")
    print(f"Alfred 2FA: {'Enabled 🤖' if use_alfred else 'Disabled ⚠️'}")
    print("="*60)

    automation = BanksyAutomation(use_alfred_2fa=use_alfred)

    # Set up signal handler for clean shutdown
    def signal_handler(sig, frame):
        print("\n⚠️  Shutting down gracefully...")
        if automation.refresh_process and automation.refresh_process.poll() is None:
            automation.refresh_process.terminate()
            try:
                automation.refresh_process.wait(timeout=5)
            except:
                automation.refresh_process.kill()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)

    # Run the automation
    success = automation.run(banksy_args)

    sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()