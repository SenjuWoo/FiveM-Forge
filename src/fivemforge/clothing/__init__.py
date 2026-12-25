"""Clothing, props, tattoos and peds of GTA V: reading, writing, checking and modelling, without the game.

names     slots and the file names the game looks for
rsc       reads .ydd and .ytd in milliseconds
ymt       the ped variation file and the metadata beside it
ydd       writes a model from vertex arrays
images    pixels, recolouring, texture dictionaries
skeleton  bone table, body zones, automatic weights, test poses
pack      a pack in memory: scan loose files, read resources, number, write
work      merge, split, replace, add textures
check     findings for all of it
model     any mesh to a clothing model
texture   logos on the garment, UV map to paint on
look      pictures of the finished files
numbers   global number <-> collection and local index of the game's own items
tattoo    tattoo packs
peds      add-on peds
"""
