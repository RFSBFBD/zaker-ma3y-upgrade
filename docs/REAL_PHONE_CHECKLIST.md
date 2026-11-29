# Real-phone checklist (what only a real device can confirm)

Nothing here was tested on a real phone. Headless Chrome with synthetic touch is the most that was done. Run this on at least one Android (Chrome)
and one iPhone (Safari) against the deployed HTTPS address. Mark each line PASS or FAIL and note the device and browser version.

## Before you start
- [ ] The app is served over HTTPS (microphone, camera, push and "add to home screen" need it).
- [ ] You have one test student and the admin account. Use a fictional lecture only.

## Recording and microphone
- [ ] First tap on Record shows the browser's microphone permission prompt. Allow it.
- [ ] Deny it once: the student sees a calm Arabic message with a way to retry, not a technical error.
- [ ] A 2-minute recording with the screen locked or the app in the background: does it keep recording? (iOS Safari usually pauses it. Note what happens.)
- [ ] Stop, then check the transcript appears and the lecture reaches "ready".

## Camera and photos
- [ ] "Choose a file" offers the camera and the photo library. Take one photo of a printed page: it uploads and reads.
- [ ] Upload 3 photos at once as one lecture.
- [ ] A photo bigger than 15 MB is refused with a friendly message.

## Touch
- [ ] Pinch to zoom and pan on the content map and on an image from the library.
- [ ] The notes canvas: write and draw with a finger, undo, add an image.
- [ ] Tap targets are easy to hit at 390 px wide, in Arabic (right-to-left) and English.
- [ ] The keyboard does not cover the chat input.

## Push notifications
- [ ] On the account page, turn on notifications and allow the prompt.
- [ ] Upload a lecture and wait: a "lecture is ready" notification arrives, and tapping it opens that lecture.
- [ ] iPhone: push only works after "Add to Home Screen" (iOS 16.4 or later). Confirm that path.
- [ ] Turn it off again and confirm nothing arrives.

## Study features
- [ ] Ask a question, check the citation scrolls to the right passage.
- [ ] Switch the chat to "from the web", ask something not in the lecture, confirm the answer is labelled external with a link.
- [ ] A flashcard review session: Again / Hard / Good / Easy, and the next due time looks sensible (a first "Good" is a short step, then days).

## Report back
For each FAIL: device, browser version, what you did, what you saw, a screenshot.
