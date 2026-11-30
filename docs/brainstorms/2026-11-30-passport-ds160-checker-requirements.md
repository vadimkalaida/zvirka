---
date: 2026-11-30
topic: passport-ds160-checker
---

# Offline Passport ↔ DS-160 Checker

## Summary

An offline desktop app (Windows as the real target, Mac for development testing) that takes DS-160 review-page screenshots or pasted DS-160 text plus a photo/scan of the client's passport or ID, and shows field by field where they match, where they don't, and where the app couldn't read reliably. Nothing leaves the computer. Handwriting-to-docx is deferred to v2.

---

## Problem Frame

The user's father prepares US visa applications (DS-160) for Ukrainian clients. Before submitting, he double-checks that the identity data he typed into the DS-160 — name, date of birth, passport number, issue and expiry dates — matches the client's passport exactly. A single wrong digit or letter can cause problems at the consulate.

Today he does this by taking two screenshots of the DS-160 review page and a photo of the passport and asking Gemini to compare them. It works, but every client's passport data and personal details are uploaded to an online service. He wants the same check without the data ever leaving his PC.

His working machine is a Windows PC with 16 GB RAM and a 4-core CPU, likely with no dedicated GPU. Clients are mostly Ukrainian citizens holding Ukrainian international (biometric) passports, but he also receives ID cards and passports from other countries.

---

## Actors

- A1. Visa assistant (the father): runs every check, reads results, fixes the DS-160 when a mismatch is shown. Ukrainian speaker, comfortable with Word and screenshots, not a technical user.
- A2. Developer (the user): builds and tests the app on a Mac before handing a Windows installer to A1.

---

## Key Flows

- F1. Check a client's DS-160 against their passport
  - **Trigger:** A1 has filled a client's DS-160 and reached the review page.
  - **Actors:** A1
  - **Steps:**
    1. A1 adds the DS-160 data — pastes one or more screenshots (usually two: personal info and passport info pages) or pastes text copied from the review page.
    2. A1 adds the passport/ID image — pasted, dragged in, or chosen from disk.
    3. A1 starts the check.
    4. The app shows a results table, one row per field, with mismatches and unreadable fields visually prominent.
    5. A1 fixes any mismatch in the DS-160 (outside the app) and optionally re-runs the check.
  - **Escape path:** if the passport image is too blurry, cropped, or glared for the app to read the core fields, it says so and asks for a better image instead of producing a partial "all good" result.
  - **Outcome:** A1 knows, within seconds, whether the DS-160 identity data is safe to submit, and exactly which fields need attention.
  - **Covered by:** R1–R16

---

## Requirements

**Inputs**
- R1. The app accepts DS-160 data as one or more screenshot images of the DS-160 review page (the "Name Provided / Full Name in Native Alphabet / … / Passport/Travel Document Number / Issuance Date / Expiration Date" layout).
- R2. The app also accepts DS-160 data as plain text copied from the DS-160 review page in a browser. Screenshots remain the default; paste-text is an alternative that removes reading errors on the DS-160 side.
- R3. The app accepts one passport or ID image per check: a scan, a phone photo, or a screenshot. Images may be slightly tilted, unevenly lit, or have some glare.
- R4. Every image input can be provided by clipboard paste (Ctrl+V / Cmd+V), drag-and-drop, or a file picker.

**Fields checked**
- R5. For Ukrainian international passports, the app checks: surname, given name(s), full name in native (Cyrillic) alphabet, sex, date of birth, nationality, passport number, issuance date, expiration date, and issuing authority code (which A1 enters in the DS-160 "City where issued" field, e.g. a 4-digit code). Place of birth is checked best-effort.
- R6. For passports and ID cards from other countries, the app checks the fields that the document's machine-readable zone (MRZ) carries — surname, given name(s), document number, nationality, date of birth, sex, expiration date — and marks other fields as "check by eye".
- R7. Both passport formats (2-line MRZ) and ID-card formats (3-line MRZ) are supported.
- R8. DS-160 fields the passport cannot confirm (address, job, national ID number, travel plans, etc.) are not compared and do not clutter the results.

**Comparison rules**
- R9. Values that are the same information in different formats count as a match. At minimum: DS-160 long dates (`17 MAY 1988`) vs passport dates (`17 ТРА/MAY 88`) vs MRZ dates; DS-160 `SURNAME, GIVEN` vs passport's separate surname and given-name fields; DS-160 country names (`UKRAINE`) vs passport nationality codes/labels; `FEMALE`/`MALE` vs `F`/`M`.
- R10. Differences that matter to the consulate are always mismatches — any differing letter or digit in names, passport number, or dates. The app does not "fuzzy-forgive" real typos.
- R11. The app uses the MRZ check digits to detect its own reading errors on the passport. A field whose MRZ check digit fails is not reported as a match.
- R12. The app never shows a field as a match unless it is confident in both values. When unsure, it marks the field "check by eye" instead of guessing.

**Results**
- R13. Results are shown as a table: one row per field, with the DS-160 value, the passport value, and a status of match / mismatch / check by eye. Mismatches and check-by-eye rows stand out clearly (e.g., color and icon), and an overall verdict is visible at a glance.
- R14. If the core passport fields cannot be read at all (no readable MRZ and no readable data page), the app shows a clear "couldn't read this passport — try a sharper, straight-on photo" message instead of a results table.
- R15. A check completes in seconds on A1's PC (16 GB RAM, 4-core CPU, no GPU).

**Privacy, platform, and delivery**
- R16. The app works with no internet connection at all and makes no network calls. Client images and data never leave the computer.
- R17. The app keeps no history: no client database, no saved images, no logs containing client data. Closing or clearing the window discards everything.
- R18. The user interface is in Ukrainian.
- R19. The app runs on Windows (primary target, A1's machine) and on macOS (for A2's development testing), with the same behavior on both.
- R20. A1 installs the app with a normal installer and no technical setup; after install, nothing else needs downloading.

---

## Acceptance Examples

- AE1. **Covers R9.** Given the DS-160 shows Date of Birth `17 MAY 1988` and the passport shows `17 ТРА/MAY 88` with MRZ `880517`, when A1 runs the check, the Date of Birth row shows match.
- AE2. **Covers R10, R13.** Given the DS-160 shows passport number `AB123457` and the passport shows `AB123456`, when A1 runs the check, the passport-number row shows mismatch with both values visible, and the overall verdict signals a problem.
- AE3. **Covers R11, R12.** Given a photo where glare makes one MRZ character unreadable and its check digit fails, when A1 runs the check, the affected field shows check by eye, never match.
- AE4. **Covers R6, R7.** Given a Polish ID card (3-line MRZ), when A1 runs the check, MRZ-covered fields are compared normally and non-MRZ fields (e.g., issuing authority) show check by eye.
- AE5. **Covers R14.** Given a passport photo too blurry to find the MRZ or data-page text, when A1 runs the check, the app asks for a better photo and shows no results table.
- AE6. **Covers R2.** Given A1 pastes text copied from the DS-160 review page instead of screenshots, when A1 runs the check, results are identical to what screenshots of the same page would produce.
- AE7. **Covers R16.** Given the computer has Wi-Fi turned off and no network, when A1 runs a full check, it completes normally.

---

## Success Criteria

- A1 stops using Gemini for DS-160 ↔ passport checks because the app is faster and he trusts it at least as much.
- On a set of real (or realistic test) Ukrainian passports, the app never reports a false match on a field that actually differs.
- False alarms (mismatch on a field that actually matches) are rare enough that A1 doesn't learn to ignore red rows.
- A planner can build this without inventing which fields are checked, what counts as a match, how uncertainty is shown, or what happens with unreadable images.

---

## Scope Boundaries

- Handwriting photo → .docx/.txt transcription — deferred to v2. v1 should not make adding it later harder, but builds nothing for it now.
- Comparing handwritten notes against A1's Word questionnaire (the original "comparison" idea) — replaced by the passport check.
- Checking DS-160 fields the passport cannot confirm (address, employment, education, travel, national ID number).
- Auto-filling the DS-160, or transliterating/translating Ukrainian answers into English.
- The job-description translation work A1 also does.
- Any online or cloud fallback, user accounts, sync, or telemetry.
- Client history, saved sessions, or a client database.
- Mobile apps.

---

## Key Decisions

- Rule-based comparison, not a local AI model: A small local vision-language model on a CPU-only PC would take minutes per check and can confidently invent characters — the worst failure mode for a passport check. Text recognition plus MRZ check digits plus explicit matching rules is fast and predictable.
- Uncertainty is a first-class result: "check by eye" exists so the app never converts doubt into a false match.
- DS-160 paste-text as an alternative input: low cost, and it removes one entire side of reading errors. Screenshots remain the default so A1's habit doesn't have to change.
- MRZ-only coverage for non-Ukrainian documents: keeps v1 bounded while still supporting every ICAO-standard passport and ID card.
- Ukrainian UI: A1 reads it fastest.
- No persistence: the privacy motivation for leaving Gemini extends to not leaving client data on disk.

---

## Dependencies / Assumptions

- The DS-160 review page layout stays stable (label on the left, value on the right). A redesign of the DS-160 site would require updating the field extraction.
- Ukrainian international passports carry a standard 2-line MRZ; issuance date and issuing authority are printed only on the data page, not in the MRZ, so those two fields depend on reading the printed page and are more likely to land on "check by eye".
- Realistic test images are needed: DS-160 review-page screenshots (two examples exist) and passport images. Real client passports must not be committed to the repo or shared outside the machine; specimen or redacted images are preferred for automated tests.
- Unverified assumption: text copied from the DS-160 review page in a browser preserves label/value pairing well enough to parse.

---

## Outstanding Questions

### Deferred to Planning

- [Affects R16, R19][Technical] Which offline text-recognition engine(s) to use, and whether one engine works well on both Windows and macOS or each platform uses its own built-in OCR.
- [Affects R2][Needs research] What exactly the DS-160 review page produces when copied as text in Chrome/Edge, and how robust parsing it is.
- [Affects R5][Needs research] Exact layout of Ukrainian international passport data pages across issue generations (older vs current biometric), including where the issuing authority code and Cyrillic name appear.
- [Affects R3, R14][Technical] How much image cleanup (deskew, crop to document, glare handling) is needed for typical phone photos.
- [Affects R19, R20][Technical] Cross-platform app stack, installer format, and how to avoid Windows SmartScreen / macOS Gatekeeper warnings scaring A1 on first launch.
- [Affects R13][Technical] Whether to show a cropped snippet of the passport image next to each "check by eye" row so A1 can verify without opening the full image.
