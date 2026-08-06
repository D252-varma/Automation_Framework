import sys
from tests.ui.test_reserve_ticket_for_event import EventDetailsPage
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    ep = EventDetailsPage(page)
    print("EventDetailsPage Base URL:", ep.base_url)
    browser.close()
