using System;
using System.Linq;
using CitizenFX.FiveM.Server;
using CitizenFX.FiveM.Shared;
using CitizenFX.FiveM.Shared.Script;
using CitizenFX.FiveM.Shared.Serialization;

namespace {{Name}}.Server
{
    public class Main : IScript
    {
        private readonly RateLimit _limit = new RateLimit(0.5, 3);
        private string _resource = "";
        private int _inviteSeconds;
        private int _blipSeconds;
        private Invites _invites = null!;

        public void Initialize()
        {
            _resource = Native.GetCurrentResourceName();
            _inviteSeconds = Native.GetConvarInt($"{_resource}:inviteSeconds", 30);
            _blipSeconds = Native.GetConvarInt($"{_resource}:blipSeconds", 120);
            _invites = new Invites(_inviteSeconds);

            // Named methods, not lambdas: [FromSource] is read from the method.
            API.OnNetEvent($"{_resource}:accept", new Action<CallSource, int>(OnAccept));
            API.OnEvent("playerDropped", new Action<CallSource, string>(OnDropped));
        }

        [OnCommand("meet", Restricted = false)]
        public void OnMeet([FromSource] CallSource source, [FromRawCommand] string raw)
        {
            int player = source;
            if (player == 0) return; // the server console has no place to meet at
            if (!_limit.Allow(player, Native.GetGameTimer())) { Notice(player, "slow_down"); return; }

            var target = Input.PlayerId(raw.Split(' ', StringSplitOptions.RemoveEmptyEntries).ElementAtOrDefault(1));
            if (target == null || target == player || !Native.DoesPlayerExist($"{target}")) { Notice(player, "nobody"); return; }
            if (!_invites.Send(player, target.Value, Native.GetGameTimer())) { Notice(player, "pending"); return; }

            Send(target.Value, "invite", player, Native.GetPlayerName($"{player}"), _inviteSeconds);
            Notice(player, "sent");
        }

        private void OnAccept([FromSource] CallSource source, int from)
        {
            int player = source;
            var host = Input.PlayerId(from);
            if (host == null || !_limit.Allow(player, Native.GetGameTimer())) return;
            if (!_invites.Accept(host.Value, player, Native.GetGameTimer()) || !Native.DoesPlayerExist($"{host}")) return;

            // The position is read here and only after both agreed: no client can ask for the place of somebody else.
            var place = Native.GetEntityCoords(Native.GetPlayerPed($"{host}"));
            Send(player, "meet", place.X, place.Y, place.Z, Native.GetPlayerName($"{host}"), _blipSeconds);
            Notice(host.Value, "coming", Native.GetPlayerName($"{player}"));
        }

        private void OnDropped([FromSource] CallSource source, string reason)
        {
            _invites.Forget(source);
            _limit.Forget(source);
        }

        private void Notice(int player, string text, string value = "") => Send(player, "notice", text, value);

        private void Send(int player, string name, params object[] values) => API.EmitClient(player, $"{_resource}:{name}", values);
    }
}
