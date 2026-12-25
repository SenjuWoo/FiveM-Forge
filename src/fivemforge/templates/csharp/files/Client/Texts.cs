using System;
using System.Collections.Generic;

namespace {{Name}}.Client
{
    /// <summary>The texts of one language: lines of "key = text". What is missing there stays English.</summary>
    public sealed class Texts
    {
        private readonly Dictionary<string, string> _texts = new Dictionary<string, string>();

        /// <param name="read">returns the content of a file in locales/, or null</param>
        public Texts(string language, Func<string, string?> read)
        {
            Add(read("en"));
            if (language != "en") Add(read(language));
        }

        public string Get(string key, params object[] values)
        {
            return _texts.TryGetValue(key, out var text) ? string.Format(text, values) : key;
        }

        private void Add(string? content)
        {
            foreach (var line in (content ?? "").Split('\n'))
            {
                var at = line.IndexOf('=');
                if (at > 0) _texts[line.Substring(0, at).Trim()] = line.Substring(at + 1).Trim();
            }
        }
    }
}
