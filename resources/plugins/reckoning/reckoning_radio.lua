-- Radio calls for all modules.
--
-- Calls on one frequency wait for each other, whichever module makes them. They are
-- spoken through SRS if the user has set that up for MOOSE, with a Moose_MSRS.lua file
-- in Saved Games\DCS\Config. MOOSE reads that file itself, so its keys never get into
-- a mission or a save. Without it the calls are shown as text.

RECKONING.radio = { queues = {}, voices = {} }

local radio_calls = RECKONING.radio

local TEXT_SECONDS_MIN = 8

function radio_calls:has_voice()
    if self.broken or RECKONING.option("radioCalls") == "Text only" then
        return false
    end
    return MSRS ~= nil and MSRS.ConfigLoaded == true and os ~= nil and io ~= nil
end

local function show(side, frequency, from, text)
    if from then
        text = from .. ": " .. text
    end
    if frequency then
        text = string.format("[%.3f] %s", frequency, text)
    end
    local seconds = math.max(TEXT_SECONDS_MIN, math.ceil(#text / 12))
    trigger.action.outTextForCoalition(side, text, seconds)
end

function radio_calls:queue(side, frequency, modulation)
    local key = string.format("%d %.3f %d", side, frequency, modulation)
    if not self.queues[key] then
        local voice = MSRS:New(nil, frequency, modulation)
        voice:SetCoalition(side)
        -- An error in here would stop MOOSE's queue for good, and take every later call
        -- with it.
        local speak = voice.PlayTextExt
        voice.PlayTextExt = function(msrs, text, ...)
            local spoken = not self.broken
                and RECKONING.guard("Voice", speak, msrs, text, ...)
            if not spoken then
                self.broken = true
                if not RECKONING.option("textWithVoice") then
                    -- MOOSE passes the speaker on as the label, its ninth argument. Without
                    -- a speaker that is a default of its own.
                    local from = select(8, ...)
                    show(side, frequency, from ~= msrs.Label and from or nil, text)
                end
            end
        end
        self.voices[key] = voice
        self.queues[key] = MSRSQUEUE:New("Reckoning " .. key)
    end
    return self.queues[key], self.voices[key]
end

--- Makes a radio call.
-- call.side        coalition.side (required)
-- call.text        what is said (required)
-- call.from        who says it
-- call.frequency   in MHz; the side's command frequency if omitted
-- call.modulation  radio.modulation; AM if omitted
-- call.priority    1 to 100, higher goes first; 50 if omitted
-- call.sound       a sound file in the mission, played if there is no voice
-- call.voice_only  true if whoever makes the call shows the text
function radio_calls:say(call)
    local command = (RECKONING.data.radio or {})[call.side] or {}
    local frequency = call.frequency or command.frequency
    local modulation = call.modulation or command.modulation or 0
    local voice = frequency ~= nil and self:has_voice()
    if voice then
        voice = RECKONING.guard("Radio call", function()
            local queue, msrs = self:queue(call.side, frequency, modulation)
            assert(
                queue:NewTransmission(
                    call.text, nil, msrs, nil, 1, nil, nil, nil, frequency, modulation,
                    nil, nil, nil, nil, call.from, nil, nil, nil, call.priority
                ),
                "the call was refused"
            )
        end)
    end
    if not call.voice_only and (not voice or RECKONING.option("textWithVoice")) then
        show(call.side, frequency, call.from, call.text)
    end
    if call.sound and not voice then
        trigger.action.outSoundForCoalition(call.side, call.sound)
    end
end
