# Text and keyboard input

## Slurb Sans

![Slurb Sans with Portuguese names, diacritics, numbers and symbols at four sizes](examples/slurb-sans.png)

Run the following from the repository root. Use `python3` on Linux and omit the executable suffix there.

```shell
python compiler/driver.py test desktop/graphics --target typography
python compiler/driver.py build desktop/graphics --target specimen
desktop/graphics/build/slurb/specimen.exe
```

The [example](graphics/examples/specimen.slurb) writes `specimen.png`, `specimen.ppm` and an isolated `alphabet.png` in the working directory. The [original face](graphics/face.slurb) and [additional glyphs](graphics/repertoire.slurb) use a twenty-unit em. Coordinates describe the center of each stroke. The build requires no downloaded character tables or host fonts.

The Latin set covers printable ASCII, Latin-1 from U+00A0 through U+00FF except discretionary soft hyphen, Latin Extended-A, Romanian letters with a comma below and additional accented W and Y forms. It includes both ordinal indicators, common fractions, currency, mathematical operators, directional arrows and quotation marks. A missing symbol always keeps its original text. A box on screen can still be selected and copied as the original character.

The [Greek and Cyrillic letters](graphics/alphabets.slurb) cover the other three keyboard maps, including modern Greek tonos and diaeresis, Russian Ё and Ukrainian Ґ, Є, І and Ї. The specimen contains 528 visible characters. The test checks the width of a cluster, the original spelling and the pixel coverage of both dots on narrow letters.

The [line index](graphics/text.slurb) associates each supported base and mark pair with a single caret stop. It preserves the source spelling, even when two spellings draw identical glyphs. One example is a d followed by U+030C. The second scalar changes the width as well as the appearance. Unsupported combinations stay separate. This is a deliberately explicit repertoire, with no claim of general Unicode normalization, grapheme segmentation or script shaping.

A font caches up to 256 glyphs. Eight coverage values share a 64-bit word. Each font size retains at most 1 MiB of logical mask data, excluding vector spare capacity, metadata and the next mask under construction. The [test](graphics/tests/typography.slurb) forces replacement at 256 pixels, redraws the evicted glyph from its decomposed spelling and compares all pixels.

## Wrapping and selection

[Paragraph](graphics/paragraph.slurb) uses a measured width and the same cluster index as the caret. It prefers breaks at spaces and hyphens, keeps nonbreaking spaces inside a word and splits an oversized word at a complete cluster. A soft break adds no character to the stored or selected text. Home, End and vertical motion follow visual rows. The caret remembers which side of a shared break the user selected and the preferred column for vertical moves. A label can report `WrappedHeight` for a proposed width.

A system service may count Unicode scalar values. `TextLine.ScalarOffset` maps an editable caret position to that offset, and `StopAtScalar` returns −1 for a position inside a supported cluster. `ScalarSlice` gives a reader the requested part of the source string. For a decomposed ç, a reader can query the cedilla separately but a selection cannot start between the c and its accent.

## Native input

An application decides when to connect to a display. Off-screen panels and the font renderer need no keyboard or window service. [The adapter](native/host.slurb) keeps pending units and accents per peer. `Signal.Text` carries one committed string. A commit containing several characters has code zero. An application should use the string when editing a document. `Signal.Compose` replaces the in-progress text in the focused field. An empty preview cancels composition and restores the previous selection. A preview never invokes an application's committed text handler.

* [Linux](native/linux.slurb) opens an X input method for a connection and keeps an input context per window. The [Xlib input method](https://www.x.org/releases/current/doc/libX11/libX11/libX11.html) owns the preedit and candidate display. When it advertises `XIMPreeditPosition` with `XIMStatusNothing` and accepts the attributes, the adapter supplies `XNSpotLocation` after a paint. Otherwise it uses host placement. Slurb handles committed results, including the retry when the first buffer is too small. When a context is unavailable, the adapter still handles basic key symbols, Latin-1 and selected dead keys. It adopts the environment's character locale if the process started in the C locale. Numeric formatting is untouched.
* [Windows](native/windows.slurb) handles ordinary UTF-16 input, supplementary characters and [input method messages](https://learn.microsoft.com/en-us/windows/win32/intl/wm-ime-composition). The [composition reader](native/composition.slurb) copies the complete string before releasing its context. Slurb paints preedit text. Windows owns its candidate list. Only the foreground field supplies a [candidate exclusion rectangle](https://learn.microsoft.com/en-us/windows/win32/api/imm/ns-imm-candidateform) using [ImmSetCandidateWindow](https://learn.microsoft.com/en-us/windows/win32/api/imm/nf-imm-immsetcandidatewindow). Queue entries carry a ticket bound to one window, and closing the window discards pending deliveries.

After painting, `Gui.InputCaret(panel)` returns the insertion bar in physical client pixels. A read-only field, a hidden panel or a caret scrolled out of the multiline view gives an empty rectangle. [TextEdit.DrawWithCaret](graphics/edit.slurb) and [DrawLines](gui/memo.slurb) report the same coordinates they use to paint. The ordinary form and Draw pass the result to `desktop.PositionInput(peer, rect)`. A custom editor can supply its own rectangle. A false result leaves placement with the host. SlurbOS uses its own keyboard and has no external candidate service.

Run `python desktop/tests.py input` on Windows or `python3 desktop/tests.py input` under X11. Both tests use hidden application windows. Linux uses a [child-only Compose file](apps/tests/compose.txt) for one character, several characters, an overflow retry and an interrupted sequence. Windows tests UTF-16 decoding, direct messages, preview and cancellation, multi-unit input and reclamation. The controls test checks the insertion pixels at 100%, 125% and 200%. On the development machine an isolated Windows context accepted and returned the candidate rectangle. Ubuntu exercised the XIM style checks, nested spot argument and host placement fallback. A live third-party candidate window remains unverified on both hosts.

## Interface size

Ctrl+Shift+I cycles through 100%, 125%, 150%, 175% and 200% in Draw, Coffee and the viewer. It enlarges the whole interface, including the icon geometry, hit targets and space between controls. The document zoom remains independent. Windows and Linux can start at a chosen size with `SLURB_UI_SCALE`. The display scale still applies. [Approved Draw launches](permissions.md#try-the-current-implementation) in SlurbOS read a private per-user preference and save the new choice on normal exit. It is specific to that installation and release for the current boot.

## Choose a keyboard in SlurbOS

![A SlurbOS desktop preview of Portuguese (Brazil ABNT2), with Pão de açúcar in the test field](examples/keyboard.png)

The first `desktop` session on a fresh UEFI filesystem opens **Keyboard layout**. Type a name or code such as `Brasil`, `ABNT2` or `US Intl` using US letter positions. Up and Down change the selection. Tab goes from search to the test field. Clicking a result also takes you there. In a wide view, Shift and AltGr show additional characters on the diagram. A tinted key starts an accent. Use the physical Shift or right Alt key when typing.

On a Brazilian keyboard try **Pão de açúcar**. On US International, press the tilde and then **a** for **ã**, or apostrophe and then **c** for **ç**. Ordinary US leaves both punctuation keys literal. Press Escape to cancel a pending accent. **Clear** erases your sample. Slurb discards all test text when you close the picker.

Press Enter or choose **Use layout**. The choice takes effect in the current desktop. To revisit it, open **Apps** with Ctrl+G and press K. Ctrl+Space temporarily switches between the saved choice and US. With US selected it cycles through US, US International and ABNT2. A temporary switch leaves the saved default alone.

Close the desktop normally to record your choice. The [session launcher](../kernel/core/jobs.slurb) stores a short versioned code like `SLK1-02` in `keyboard.cfg`. A RAM filesystem lasts for the current boot. With persistent storage the next boot remembers the layout. A conflicting or unrecognized file is preserved. The current picker configures graphical apps using the newer input protocol. The recovery console and older clients still use US keys.

### Supported layouts

The [catalog](keyboard/catalog.slurb) has 30 starter maps covering printable positions, including the additional ISO and Brazilian keys. They include selected right Alt combinations and accent pairs. Hardware-specific function keys, arbitrary custom layouts and input engines for other writing systems are separate work.

| Group | Choices |
| --- | --- |
| English | US, US International, UK, US Dvorak, US Colemak |
| Portuguese and Spanish | Brazil ABNT2, Portugal, Spain, Latin America |
| French and German | France, Belgium, Canada, Germany, Swiss French, Swiss German |
| Other Latin keyboards | Italian, Swedish/Finnish, Danish, Norwegian, Icelandic, Polish, Czech, Slovak, Hungarian, Romanian, Croatian/Slovenian, Turkish Q |
| Other alphabets | Greek, Russian, Ukrainian |

Slurb supplies the [key mapping](keyboard/map.slurb) and every [letter shape](graphics/alphabets.slurb). Reference diagrams for physical key placement include [ABNT2](https://learn.microsoft.com/en-us/globalization/keyboards/kbdbr_2), [US International](https://www.kbdlayout.info/KBDUSX/) and [Portugal](https://www.kbdlayout.info/KBDPO/).

Run `python compiler/driver.py test desktop/keyboard` to check the maps, dead keys, searchable list and narrow layouts. `python desktop/tests.py keyboard` compares the rendered Brazilian preview with the guest. For the two-boot test use `python kernel/tests/boot.py vmware --desktop --disk`. The test creates its own blank virtual disk under `build/`.
