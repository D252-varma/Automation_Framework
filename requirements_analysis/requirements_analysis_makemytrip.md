# Requirements Analysis — MakeMyTrip Web Automation Suite

## Overview
This document contains the functional requirement specifications for automating the MakeMyTrip web application (`https://www.makemytrip.com`).

---

## 1. Flight Search & Booking Module
- **Primary Goal**: Search, filter, select, and proceed to booking for domestic and international flights.
- **Key Scenarios**:
  - **One-Way & Round-Trip Search**: Enter origin city (e.g. `DEL`, `BOM`, `BLR`), destination city, departure date, and traveller class (`Economy/Premium Economy`).
  - **Flight Results Filtering**: Filter search results by Non-Stop vs 1-Stop, Departure Time windows, and preferred Airlines (e.g., IndiGo, Air India).
  - **Fare Selection & Checkout**: Select preferred flight offer, view fare details, and proceed to passenger details page.

---

## 2. Hotel Search & Booking Module
- **Primary Goal**: Search hotels by city, date, room count, and guest count.
- **Key Scenarios**:
  - **City & Location Search**: Search hotels by destination city (e.g. `Goa`, `Mumbai`, `Delhi`), check-in date, check-out date, and guest selection.
  - **Filter & Sort Options**: Filter by user rating, price range, and star rating.
  - **Room Selection**: View property details, select room type, and proceed to review booking page.

---

## 3. User Authentication & Session State
- **Primary Goal**: Handle user login modal / persistent session state reuse.
- **Key Scenarios**:
  - **Login Modal Dismissal**: Automatically detect and handle login modal overlays (`[role="dialog"] button`, `#phone-login-modal`).
  - **Session State Storage**: Persist authenticated session cookies (`makemytrip_state.json`) for seamless automation runs without repeating OTP logins.
