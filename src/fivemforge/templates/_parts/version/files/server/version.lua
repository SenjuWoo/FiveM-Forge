--@if ui=ox
lib.versionCheck('{{repository}}')
--@else
-- One line in the console when GitHub has a newer release than this copy.
CreateThread(function()
    local resource = GetCurrentResourceName()
    local status, body = PerformHttpRequestAwait('https://api.github.com/repos/{{repository}}/releases/latest')
    local release = status == 200 and json.decode(body)
    if not release then return end

    local function number(version)
        local major, minor, patch = tostring(version):match('(%d+)%.(%d+)%.(%d+)')
        return major and major * 1000000 + minor * 1000 + patch or 0
    end
    local installed = GetResourceMetadata(resource, 'version', 0)
    if number(release.tag_name) > number(installed) then
        print(('^3%s %s is out, this server runs %s: %s^7'):format(resource, release.tag_name, installed, release.html_url))
    end
end)
--@end
