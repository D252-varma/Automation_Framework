from core.config_manager import ConfigManager

class PayloadBuilder:
    @staticmethod
    def build_login_payload(email=None, password=None):
        if email is None:
            email = ConfigManager.get_site_credential("primary_email", "dummy_user@example.com")
        if password is None:
            password = ConfigManager.get_site_credential("primary_password", "DummyPassword123")
        return {
            "email": email,
            "password": password
        }

    @staticmethod
    def build_seat_lock_payload(show_id="SH-001", seat_ids=None):
        if seat_ids is None:
            seat_ids = ["A1", "A2"]
        return {
            "showId": show_id,
            "seatIds": seat_ids
        }

    @staticmethod
    def build_payment_payload(booking_id="BK-9988-XYZ", payment_method="Visa", amount=300.0, coupon_code="BMSNEW"):
        return {
            "bookingId": booking_id,
            "paymentMethod": payment_method,
            "amount": amount,
            "couponCode": coupon_code
        }

    # Aliases for backwards compatibility with test suites
    @staticmethod
    def build_reservation_payload(event_id="EVT-EISHHA-2026", date="2026-07-15", time="20:00", quantity=2):
        # Maps to a simulated seat lock payload for compatibility
        return {
            "showId": "SH-001",
            "eventId": event_id,
            "date": date,
            "time": time,
            "quantity": quantity,
            "seatIds": [f"A{i}" for i in range(1, quantity + 1)]
        }

    @staticmethod
    def build_checkout_payload(hold_id="HLD-8765-ABCD", payment_method="Visa", payment_token="tok_12345", total_paid=None, *args, **kwargs):
        # Maps to payment payload for compatibility
        payload = {
            "bookingId": hold_id,
            "hold_id": hold_id,
            "paymentMethod": payment_method,
            "payment_method": payment_method,
            "amount": total_paid if total_paid is not None else 300.0,
            "total_paid": total_paid if total_paid is not None else 300.0
        }
        return payload

    @staticmethod
    def build_user_payload(name="Janet", job="Software Engineer"):
        return {
            "name": name,
            "job": job
        }

    @staticmethod
    def build_api_v1_reservations_payload(quantity=2):
        return {
            "quantity": quantity
        }
