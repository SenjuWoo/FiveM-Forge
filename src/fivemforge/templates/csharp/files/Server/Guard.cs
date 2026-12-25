using System;
using System.Collections.Generic;

namespace {{Name}}.Server
{
    /// <summary>Lets a player do something `burst` times at once and `perSecond` times a second after that.</summary>
    public sealed class RateLimit
    {
        private readonly double _perSecond;
        private readonly double _burst;
        private readonly Dictionary<int, (double Left, long At)> _players = new Dictionary<int, (double, long)>();

        public RateLimit(double perSecond, double burst)
        {
            _perSecond = perSecond;
            _burst = burst;
        }

        public bool Allow(int player, long now)
        {
            var last = _players.TryGetValue(player, out var known) ? known : (Left: _burst, At: now);
            var left = Math.Min(_burst, last.Left + (now - last.At) / 1000.0 * _perSecond);
            var allowed = left >= 1;
            _players[player] = (allowed ? left - 1 : left, now);
            return allowed;
        }

        public void Forget(int player) => _players.Remove(player);
    }

    public static class Input
    {
        /// <summary>A player id a client or a command sent, or null when it cannot be one.</summary>
        public static int? PlayerId(object? value)
        {
            long id;
            switch (value)
            {
                case string text when long.TryParse(text, out var parsed): id = parsed; break;
                case byte or sbyte or short or ushort or int or uint or long: id = Convert.ToInt64(value); break;
                default: return null;
            }
            return id >= 1 && id <= 65535 ? (int)id : (int?)null;
        }
    }
}
