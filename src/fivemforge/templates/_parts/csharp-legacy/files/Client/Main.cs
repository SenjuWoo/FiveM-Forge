using System;
using System.Collections.Generic;
using CitizenFX.Core;
using static CitizenFX.Core.Native.API;

namespace {{Name}}.Client
{
    public class Main : BaseScript
    {
        private static readonly string Resource = GetCurrentResourceName();
        private static readonly string AcceptCommand = $"+{Resource}_accept";

        private readonly Texts _texts = new Texts(GetConvar("ox:locale", "en"), language => LoadResourceFile(Resource, $"locales/{language}.txt"));
        private int _host; // who asked last, 0 for nobody
        private int _hostUntil;
        private int _blip;

        public Main()
        {
            RegisterCommand(AcceptCommand, new Action(Accept), false);
            RegisterCommand($"-{Resource}_accept", new Action(() => { }), false);
            RegisterKeyMapping(AcceptCommand, _texts.Get("accept_key"), "keyboard", "Y");

            EventHandlers[$"{Resource}:invite"] += new Action<int, string, int>(OnInvite);
            EventHandlers[$"{Resource}:meet"] += new Action<float, float, float, string, int>(OnMeet);
            EventHandlers[$"{Resource}:notice"] += new Action<string, string>((text, value) => Notify(_texts.Get(text, value)));
            EventHandlers["onResourceStop"] += new Action<string>(OnStop);

            TriggerEvent("chat:addSuggestion", "/meet", _texts.Get("command_help"),
                new[] { new Dictionary<string, object> { ["name"] = "id", ["help"] = _texts.Get("command_id") } });
        }

        private void OnInvite(int from, string name, int seconds)
        {
            _host = from;
            _hostUntil = GetGameTimer() + seconds * 1000;
            var key = $"~INPUT_{unchecked((uint)GetHashKey(AcceptCommand)):X8}~"; // the key the player chose, drawn by the game
            BeginTextCommandDisplayHelp("STRING");
            AddTextComponentSubstringPlayerName(_texts.Get("invited", name, key));
            EndTextCommandDisplayHelp(0, false, true, 8000);
        }

        private void Accept()
        {
            if (_host == 0 || GetGameTimer() > _hostUntil) return;
            TriggerServerEvent($"{Resource}:accept", _host);
            _host = 0;
        }

        private async void OnMeet(float x, float y, float z, string name, int seconds)
        {
            RemoveMark();
            var blip = _blip = AddBlipForCoord(x, y, z);
            SetBlipSprite(blip, 280);
            SetBlipColour(blip, 5);
            SetBlipRoute(blip, true);
            BeginTextCommandSetBlipName("STRING");
            AddTextComponentSubstringPlayerName(name);
            EndTextCommandSetBlipName(blip);
            Notify(_texts.Get("marked", name));

            await Delay(seconds * 1000);
            if (_blip == blip) RemoveMark();
        }

        private void OnStop(string resource)
        {
            if (resource != Resource) return;
            RemoveMark();
            TriggerEvent("chat:removeSuggestion", "/meet");
        }

        private void RemoveMark()
        {
            if (_blip != 0) RemoveBlip(ref _blip);
            _blip = 0;
        }

        private static void Notify(string text)
        {
            BeginTextCommandThefeedPost("STRING");
            AddTextComponentSubstringPlayerName(text);
            EndTextCommandThefeedPostTicker(false, true);
        }
    }
}
