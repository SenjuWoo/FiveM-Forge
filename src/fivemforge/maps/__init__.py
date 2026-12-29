"""Maps, props and interiors.

    geo         quaternions and boxes: the one place that knows which rotations are stored inverted
    meta        ymap and ytyp as plain dicts, read from the game's binary or CodeWalker XML, written as XML
    bounds      collision: ybn read (binary, XML) and written (XML), surface materials, flag sets
    drawable    ydr written as XML from meshes: shaders, vertex layouts, LODs, lights
    surfaces    the built-in material palette and its generated textures
    models      size, LOD distance and kind of the game's own models, names of its map files and interior timecycles
    places      placements in and out: Menyoo, Map Editor, vMenu, ymap, json, lua, coordinate lists
    build       map build: placements to a finished resource
    props       map prop: a mesh to a prop, with blender/prop.py
    interior    map mlo: a room description to a layout with walls, openings, stairs and portals
    shell       that layout to meshes and collision
    package     what every generated resource shares: conversion with read-back, manifest, fxmanifest, Enhanced copies
    check       validator rules for ymap, ytyp, ybn and whole resources
    findings    the rules by name, and what one finding is
    judge       rules that need the files of the game or the triangles: twins of a collision, far models, occluders, open shells
    merge       map merge: clashes between resources, several edits of one game ymap into one
    plan        map info: text and top-down plan, drawn with canvas (PNG without a library)
    twins       the copies of a map the game has (hei_, lr_ ...)
    do/         one module for each action of `map` that came later: arguments, examples, answer
    said        places and sizes as people type them

Buildings of the game (map open, cut, place, occluders):

    site        what stands at a place: models, collision, occluders, far models; walls, ground, the room behind a wall
    rays        what a line meets among many triangles
    carve       volumes taken out of triangles, at any angle
    cutmodel, cutsolid, occluders    the same for a model, a collision, an occluder
    holes       one opening in everything that stands there, written as the files of a resource, and the walk through it
    walkin      map open: an opening and an interior behind it
    elsewhere   map open --instance: a room under the map, by key press
    cuts, blind map cut and map occluders
    settle      map place: something of one's own on the ground
    pull, lot   one house out of a row of them, and the ground where it stood
    drawn       the triangles of a finished ydr
    scene       map view --world: a resource in the city around it

    view        map view: pictures of the finished files, with blender/map_render.py
"""
