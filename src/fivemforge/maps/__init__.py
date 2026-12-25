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
    merge       map merge: clashes between resources, several edits of one game ymap into one
    plan        map info: text and top-down plan, drawn with canvas (PNG without a library)
    view        map view: pictures of the finished files, with blender/map_render.py
"""
