import sys
import os
from playwright.sync_api import sync_playwright

def main():
    url = "https://webook.com/en/sa/ruh/sports-event/events/eishha-world-cup-2026-fan-zone-tickets/book"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800}
        )
        page = context.new_page()
        page.goto(url)
        page.wait_for_timeout(3000)
        
        # Accept cookies
        combined_selector = "button:has-text('Accept all'), button:has-text('Accept All'), button:has-text('Accept')"
        btn = page.locator(combined_selector).first
        if btn.is_visible():
            btn.click()
            page.wait_for_timeout(2000)
            
        # Log in
        import sys
        sys.path.insert(0, str(Path(__file__).parent.parent.absolute()))
        from core.config_manager import ConfigManager
        email = ConfigManager.get_credential("webook_email", "dummy_user@webook.com")
        password = ConfigManager.get_credential("webook_password", "DummyPassword123")
        page.get_by_label("Email").fill(email)
        page.get_by_label("Password").fill(password)
        page.get_by_role("button", name="Login").click()
        page.wait_for_timeout(8000)

        
        # Click available slot
        page.locator('p:has-text("Round 16"):not(.line-through)').first.click()
        page.wait_for_timeout(3000)
        
        # Find card and increment by 2
        card = page.locator('div[data-testid^="ticket-card-"]').filter(has_text="General Ticket - Knockout Rounds").first
        plus_btn = card.locator('button[data-testid^="qty-increment-btn-"]').first
        
        print("Clicking '+' button first time...")
        plus_btn.click()
        page.wait_for_timeout(1000)
        print("Clicking '+' button second time...")
        plus_btn.click()
        page.wait_for_timeout(2000)
        
        # Find the checkout button and click it
        checkout_btn = page.locator("button:has-text('Next: Checkout')").first
        print("Clicking 'Next: Checkout' button...")
        checkout_btn.click()
        page.wait_for_timeout(6000)
        
        # Take a screenshot on the checkout page
        os.makedirs("artifacts/screenshots", exist_ok=True)
        page.screenshot(path="artifacts/screenshots/inspect_checkout_page.png")
        print("Saved checkout page screenshot to artifacts/screenshots/inspect_checkout_page.png")
        
        # Print final URL
        print("Final URL:", page.url)
        
        # Print page elements
        h1s = page.locator("h1").all_text_contents()
        print("Checkout H1 elements:", h1s)
        
        buttons = page.locator("button").all_text_contents()
        print("Checkout buttons:", [b.strip() for b in buttons if b.strip()][:25])
        
        browser.close()

if __name__ == "__main__":
    main()
