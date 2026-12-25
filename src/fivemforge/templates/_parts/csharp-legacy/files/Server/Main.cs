using System;
using System.Collections.Generic;
using CitizenFX.Core;
using static CitizenFX.Core.Native.API;

namespace {{Name}}.Server
{
    public class Main : BaseScript
    {
        private static readonly string Resource = GetCurrentResourceName();

        private readonly int _inviteSeconds = GetConvarInt($"{Resource}:inviteSeconds", 30);
        private readonly int _blipSeconds = GetConvarInt($"{Resource}:blipSeconds", 120);
        private readonly Invites _invites;
        private readonly RateLimit _limit = new RateLimit(0.5, 3);

        public Main()
        {
            _invites = new Invites(_inviteSeconds);
            RegisterCommand("meet", new Action<int, List<object>, string>(OnMeet), false);
            EventHandlers[$"{Resource}:accept"] += new Action<Player, object>(OnAccept);
            EventHandlers["playerDropped"] += new Action<Player, string>(OnDropped);
        }

        private void OnMeet(int player, List<object> args, string raw)
        {
            if (player == 0) return; // the server console has no place to meet at
            if (!_limit.Allow(player, GetGameTimer())) { Notice(player, "slow_down"); return; }

            var target = Input.PlayerId(args.Count > 0 ? args[0] : null);
            if (target == null || target == player || !DoesPlayerExist($"{target}")) { Notice(player, "nobody"); return; }
            if (!_invites.Send(player, target.Value, GetGameTimer())) { Notice(player, "pending"); return; }

            Send(target.Value, "invite", player, GetPlayerName($"{player}"), _inviteSeconds);
            Notice(player, "sent");
        }

        // `object`: a client can send anything, and a wrong type must not become an error in the console.
        private void OnAccept([FromSource] Player source, object from)
        {
            var player = int.Parse(source.Handle);
            var host = Input.PlayerId(from);
            if (host == null || !_limit.Allow(player, GetGameTimer())) return;
            if (!_invites.Accept(host.Value, player, GetGameTimer()) || !DoesPlayerExist($"{host}")) return;

            // The position is read here and only after both agreed: no client can ask for the place of somebody else.
            var place = GetEntityCoords(GetPlayerPed($"{host}"));
            Send(player, "meet", place.X, place.Y, place.Z, GetPlayerName($"{host}"), _blipSeconds);
            Notice(host.Value, "coming", source.Name);
        }

        private void OnDropped([FromSource] Player source, string reason)
        {
            var player = int.Parse(source.Handle);
            _invites.Forget(player);
            _limit.Forget(player);
        }

        private void Notice(int player, string text, string value = "") => Send(player, "notice", text, value);

        private void Send(int player, string name, params object[] values) => Players[player].TriggerEvent($"{Resource}:{name}", values);
    }
}
