from pages.base_page import BasePage


class FlightSearchGeneratedPage(BasePage):
    """Page Object for the MakeMyTrip flight-search homepage widget.

    Hand-authored validation asset for the generic site-adapter architecture (see
    config/sites/makemytrip.yaml) — mirrors the naming convention used by pipeline-generated
    pages (e.g. pages/movie_ticket_booking_generated.py) so it can be swapped for an
    auto-generated version later without changing test code.
    """

    def navigate(self) -> None:
        """Navigates to the MakeMyTrip homepage, which loads directly into the flight-search widget."""
        super().navigate("/")

    def click_flights_tab(self) -> None:
        """Clicks the 'Flights' search-type tab."""
        self.click("flights_tab")

    def fill_from_city(self, value: str) -> None:
        """Fills the origin-city input."""
        self.fill("from_city_input", value)

    def select_from_city_suggestion(self, city: str) -> None:
        """Clicks a matching city suggestion from the origin-city autocomplete dropdown."""
        self.click("city_suggestion_option", city=city)

    def fill_to_city(self, value: str) -> None:
        """Fills the destination-city input."""
        self.fill("to_city_input", value)

    def select_to_city_suggestion(self, city: str) -> None:
        """Clicks a matching city suggestion from the destination-city autocomplete dropdown."""
        self.click("city_suggestion_option", city=city)

    def click_departure_date_field(self) -> None:
        """Opens the departure-date calendar picker."""
        self.click("departure_date_field")

    def click_search_button(self) -> None:
        """Submits the flight search."""
        self.click("search_flights_button")

    def is_results_page_visible(self) -> bool:
        """Checks whether the flight-search results listing rendered after submitting a search."""
        return self.is_visible("search_results_container")
