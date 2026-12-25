using System.Collections.Generic;
using System.Linq;

namespace {{Name}}.Server
{
    /// <summary>Open requests to meet. Nothing of the game in here, so `dotnet test` can prove every rule.</summary>
    public sealed class Invites
    {
        private readonly int _milliseconds;
        private readonly Dictionary<(int From, int To), long> _open = new Dictionary<(int, int), long>(); // game time at which it ends

        public Invites(int seconds)
        {
            _milliseconds = seconds * 1000;
        }

        /// <returns>false while the same request is still open</returns>
        public bool Send(int from, int to, long now)
        {
            if (_open.TryGetValue((from, to), out var until) && until > now) return false;
            _open[(from, to)] = now + _milliseconds;
            return true;
        }

        /// <returns>true once for a request that is still open</returns>
        public bool Accept(int from, int to, long now)
        {
            if (!_open.TryGetValue((from, to), out var until)) return false;
            _open.Remove((from, to));
            return until > now;
        }

        public void Forget(int player)
        {
            foreach (var key in _open.Keys.Where(k => k.From == player || k.To == player).ToList()) _open.Remove(key);
        }
    }
}
