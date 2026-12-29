// What to change for your server. The texts and tips are in locales/.
export const CONFIG = {
  name: "{{title}}",
  contact: "", // under the name, for example your Discord invite
  city: "Los Santos", // where the road goes
  miles: 12, // how far away that is when loading starts
  colour: "", // a colour of your own for the big sign, "#1a5a9e"; empty: the one of the look
  language: "en", // for players whose own language has no file in locales/
  languages: ["en", "de"],
  background: "", // a picture or a video in this folder ("city.jpg", "city.webm"), also named in fxmanifest.lua; empty: the freeway
  volume: 0.3, // until a player changes it, 0 to 1
  tracks: [{ file: "music/night-drive.ogg", title: "Night Drive" }],
};
