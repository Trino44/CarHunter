
#create_session.py is the script that actually uses the settings in (config.py) to log into Facebook and save your authentication session.
#By using Playwright, you can write scripts that mimic real user interactions—like clicking buttons, filling out forms,and extracting text.

from playwright.sync_api import sync_playwright #Sync: Code executes line-by-line, sequentially

from config import AUTH_STATE_FILE, FACEBOOK_BASE_URL


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        page.goto(FACEBOOK_BASE_URL)

        print()
        print("=" * 70)
        print("Log into Facebook in the opened browser window.")            #what does this part do is that it daves my fb acnt login session
        print("Once you're fully logged in (Marketplace visible,")
        print("no login/checkpoint screen), come back here and")
        print("press Enter.")
        print("=" * 70)
        input()

        context.storage_state(path=AUTH_STATE_FILE)     #Extracts all your login cookies, session tokens, and local storage data from the browser context and writes them to auth_state.json. Then it closes the browser.
        print(f"Session saved to: {AUTH_STATE_FILE}")

        browser.close()


if __name__ == "__main__":
    main()