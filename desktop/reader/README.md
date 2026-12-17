# Read the SlurbOS desktop

Start `desktop` in the UEFI guest. **Ctrl+Shift+R** turns on captions for this session. Press it again to turn them off. For a saved choice use [Settings](../desk/README.md#adjust-the-desktop) and choose Words, Characters or Controls. You can review text explicitly in every mode.

| Hold Ctrl+Shift and press | Action |
| --- | --- |
| F | Describe the current control |
| J | Read the line containing the caret |
| A | Read the selection |
| P | Give the line and column |
| U | Read the current status, including a save error |
| B | Repeat the latest announcement |
| O | Show the next page of a long caption |
| D | Ask to send announcements to a host voice, or disconnect |

Try Ctrl+G then F. Use Up and Down to choose a file, press Enter and review the line. Ctrl+A selects the document. Ctrl+Shift+A reads that selection. Type a replacement, press Ctrl+S and review the result with Ctrl+Shift+U. If someone else saved a change, use Ctrl+Shift+S for a separate copy.

[![Text detects an external change and the reader offers Save as](../examples/reader-conflict.png)](../examples/reader-conflict.png)

The reader follows focus, including the launcher, Tasks, dialogs, Text and the modal editor in Terminal. A radio button announces its name and selection. A slider announces its name, current value and limits. Words mode announces a completed word on a separator. Characters mode reads an inserted character. Controls mode omits typing feedback. A password prompt at sign-in announces only the protected field and state. Focus changes invalidate late replies. Announcements are limited to 220 bytes each. Custom canvases need their own descriptions. Older programs that only send pixels supply a window title.

## Optional local voice

Connecting exposes announcements, potentially including document text, to whoever controls **the VM host and the configured second serial port**. Only use it with a trusted host and a private local pipe. A COM port can have other destinations. The guest cannot authenticate the listener or verify that a voice played. COM1 remains the boot console. No sound card or network service is involved.

1. With the VM off, configure its **second** serial port as a named pipe. Set VMware as the server and the other end as an application. Use a local name, for example `\\.\pipe\slurb-reader` on Windows. On Linux use a Unix-domain socket in a private directory. Start the VM.
2. In the project directory on the host, run the appropriate command below. The helper waits up to ten seconds for the pipe. Use `--check` separately to synthesize a test phrase in memory without a VM or playback.
3. In the unlocked desktop press **Ctrl+Shift+D**, then **Y** within six seconds. Esc cancels. Press Ctrl+Shift+D again to disconnect. Lock, sign-out and turning off the reader end the connection. Unlocking requires fresh consent before sending any more announcements. Stop the host helper with Ctrl+C.

```powershell
python desktop/reader/speech.py --check
python desktop/reader/speech.py --pipe slurb-reader
```

```sh
python3 desktop/reader/speech.py --check
python3 desktop/reader/speech.py --pipe "$XDG_RUNTIME_DIR/slurb-reader.sock"
```

[The helper](speech.py) uses an installed Windows .NET Framework voice with a [small adapter](Voice.cs) or an existing eSpeak NG or eSpeak installation on Linux. It passes plain text on standard input. It does not record the announcements. Check the host's voice settings and privacy before using real documents. The helper is optional and captions work without it.

## Checks and protocol

Run `python desktop/reader/test_speech.py` to test fragmented, interrupted, oversized and malformed messages. The [keyboard test](../../kernel/tests/reader_session.py) reads the actual caption pixels. The [COM2 test](../../kernel/tests/speech_session.py) listens to a unique disposable pipe without playing audio and checks cancellation, repeat, disconnect and lock. See [test commands](../../kernel/tests/README.md#hypervisor-sessions).

The [guest driver](../../kernel/platform/x86_64/speaker.inc) transmits a record separator (30), ASCII `SLR1`, up to 220 bytes of UTF-8 and LF. An empty record cancels speech. A new separator discards an unfinished record. The driver serves a bounded amount per timer interrupt and never waits for a receiver. Quick changes can supersede pending speech. The [window protocol](../graphics.md#protocol-1-in-slurbos) carries focus requests and replies separately from this optional output.
