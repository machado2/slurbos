// A local Windows speech adapter. Accept only the helper's plain text
// over stdin. Never interpret the content as a script or markup.
using System;
using System.IO;
using System.Speech.Synthesis;
using System.Text;

internal static class Voice {
    private static int Main(string[] args) {
        bool test = args.Length == 1 && args[0] == "--check";
        if (!test && args.Length != 0) return 2;
        var utf8 = new UTF8Encoding(false, true);
        using (var voice = new SpeechSynthesizer()) {
            if (!test) voice.SetOutputToDefaultAudioDevice();
            Console.WriteLine("ready");
            string line;
            while ((line = Console.ReadLine()) != null) {
                voice.SpeakAsyncCancelAll();
                if (line.Length == 0 || line.Length > 296) continue;
                string text = utf8.GetString(Convert.FromBase64String(line));
                if (!test) {
                    voice.SpeakAsync(text);
                    continue;
                }
                using (var data = new MemoryStream()) {
                    voice.SetOutputToWaveStream(data);
                    voice.Speak(text);
                    voice.SetOutputToNull();
                    Console.WriteLine(data.Length);
                }
            }
            voice.SpeakAsyncCancelAll();
        }
        return 0;
    }
}
