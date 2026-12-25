-- Fields as in handling.meta; those of another class with its name in front: ['CCarHandlingData.fCamberFront'].
-- A number replaces the value of the car, a function gets it and returns the new one.
---@type table<string, { kinds: table<string, true>, fields: table<string, number|vector3|fun(own: any): any> }>
HandlingModes = {
    drift = {
        kinds = { automobile = true }, -- what GetVehicleType says: automobile, bike, boat, heli, plane ...
        fields = {
            fTractionCurveMax = function(own) return own * 0.72 end,
            fTractionCurveMin = function(own) return own * 0.8 end,
            fSteeringLock = 50.0,
        },
    },
    race = {
        kinds = { automobile = true, bike = true },
        fields = {
            fInitialDriveForce = function(own) return own * 1.08 end,
            fBrakeForce = function(own) return own * 1.1 end,
        },
    },
}
