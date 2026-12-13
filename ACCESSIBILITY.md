# Accessibility

Versekare is a visual music wallpaper for Windows, with a browser-based photo-fit editor. This statement describes the current interface and known limitations; it is not a claim of full accessibility or conformance with WCAG or another standard.

## Supported environments

- The project is designed for 64-bit Windows 10/11.
- The wallpaper can run in Lively Wallpaper or in a web browser. The photo-fit editor is opened in a web browser.
- Accessibility can vary with the browser, assistive technology, display settings, and the content shown. Compatibility with specific screen readers or other assistive technologies has not been formally tested or guaranteed.

## Current accessibility features

- The photo-fit editor uses native buttons, text inputs, and checkboxes, which can generally be operated with standard browser input methods.
- The editor exposes labels for its filter group and comparison dialog, provides alternative text for photo thumbnails based on their captions or file names, and announces some status messages to assistive technology.
- Decorative wallpaper layers are hidden from assistive technology so they do not add redundant visual effects to the reading order.

## Known limitations

- The wallpaper is primarily visual. Changes to the current lyric line and track information are not currently exposed as dedicated live announcements for screen readers.
- The wallpaper's background photos and animated visual effects may make text difficult to read for some users. The interface does not currently provide a reduced-motion setting or a user-selectable high-contrast mode.
- The photo-fit editor's search field does not currently have a separate visible label. Its comparison dialog can be closed with Escape, but keyboard focus is not currently managed or trapped inside the dialog.
- The wallpaper and editor interface text is currently in English. Lyrics appear in the language supplied by the lyric source.

## Reporting an accessibility barrier

To report an accessibility problem, open an issue using the **Bug report** form in the repository's Issues section. Mention that the report is about accessibility and include:

- The page or feature where the barrier occurs
- The steps that lead to it and what you expected to happen
- Your browser and version, assistive technology (if applicable), and relevant display settings
- Any error message or screenshot that can be shared safely

Please do not include private information, personal photos, or lyric files. The project is maintained by one author; reports and suggestions are reviewed at the owner's discretion, with no guaranteed response time.

## Ongoing work

Accessibility improvements may be made as the project develops. If you have a specific barrier or suggestion, please report it using the process above.
