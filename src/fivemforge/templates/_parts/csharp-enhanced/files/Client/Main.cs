using System;
using System.Collections.Generic;
using CitizenFX.FiveM.Client;
using CitizenFX.FiveM.Shared.Script;

namespace {{Name}}.Client
{
    public class Main : IScript
    {
        private string _resource = "";
        private string _acceptCommand = "";
        private Texts _texts = null!;
        private int _host; // who asked last, 0 for nobody
        private int _hostUntil;
        private int _blip;

        public void Initialize()
        {
            _resource = Native.GetCurrentResourceName();
            _acceptCommand = $"+{_resource}_accept";
            _texts = new Texts(Native.GetConvar("ox:locale", "en"), language => Native.LoadResourceFile(_resource, $"locales/{language}.txt"));

            API.Commands.RegisterCommand(_acceptCommand, false, new Action(Accept));
            API.Commands.RegisterCommand($"-{_resource}_accept", false, new Action(() => { }));
            Native.RegisterKeyMapping(_acceptCommand, _texts.Get("accept_key"), "keyboard", "Y");

            API.OnNetEvent($"{_resource}:invite", new Action<int, string, int>(OnInvite));
            API.OnNetEvent($"{_resource}:meet", new Action<float, float, float, string, int>(OnMeet));
            API.OnNetEvent($"{_resource}:notice", new Action<string, string>((text, value) => Notify(_texts.Get(text, value))));
            API.OnEvent("onResourceStop", new Action<string>(OnStop));

            API.EmitLocal("chat:addSuggestion", "/meet", _texts.Get("command_help"),
                new[] { new Dictionary<string, object> { ["name"] = "id", ["help"] = _texts.Get("command_id") } });
        }

        private void OnInvite(int from, string name, int seconds)
        {
            _host = from;
            _hostUntil = Native.GetGameTimer() + seconds * 1000;
            var key = $"~INPUT_{unchecked((uint)Native.GetHashKey(_acceptCommand)):X8}~"; // the key the player chose, drawn by the game
            Native.BeginTextCommandDisplayHelp("STRING");
            Native.AddTextComponentSubstringPlayerName(_texts.Get("invited", name, key));
            Native.EndTextCommandDisplayHelp(0, false, true, 8000);
        }

        private void Accept()
        {
            if (_host == 0 || Native.GetGameTimer() > _hostUntil) return;
            API.EmitServer($"{_resource}:accept", _host);
            _host = 0;
        }

        private void OnMeet(float x, float y, float z, string name, int seconds)
        {
            RemoveMark();
            var blip = _blip = Native.AddBlipForCoord(x, y, z);
            Native.SetBlipSprite(blip, 280);
            Native.SetBlipColour(blip, 5);
            Native.SetBlipRoute(blip, true);
            Native.BeginTextCommandSetBlipName("STRING");
            Native.AddTextComponentSubstringPlayerName(name);
            Native.EndTextCommandSetBlipName(blip);
            Notify(_texts.Get("marked", name));
            API.SetTimeout(() => { if (_blip == blip) RemoveMark(); }, seconds * 1000);
        }

        private void OnStop(string resource)
        {
            if (resource != _resource) return;
            RemoveMark();
            API.EmitLocal("chat:removeSuggestion", "/meet");
        }

        private void RemoveMark()
        {
            if (_blip != 0) Native.RemoveBlip(_blip);
            _blip = 0;
        }

        private static void Notify(string text)
        {
            Native.BeginTextCommandThefeedPost("STRING");
            Native.AddTextComponentSubstringPlayerName(text);
            Native.EndTextCommandThefeedPostTicker(false, true);
        }
    }
}
