;
; SoundBankAssets.s
; LadyBug
;
; Links the sound tracks used by the POKEY driver.
;
; Ownership: Place the sound bank and validate game sound IDs.
; Dependencies: SoundBank.inc and SoundDriver.Sound.
;

.segment "RODATA"
.include "SoundBank.inc"

.assert SoundBank__SOUND_LEVEL_CARD = SoundDriver__Sound__LEVEL_CARD, error, "LEVEL_CARD sound ID mismatch"
.assert SoundBank__SOUND_LEVEL_CLEAR = SoundDriver__Sound__LEVEL_CLEAR, error, "LEVEL_CLEAR sound ID mismatch"
.assert SoundBank__SOUND_TICK = SoundDriver__Sound__TICK, error, "TICK sound ID mismatch"
.assert SoundBank__SOUND_TURNSTILE = SoundDriver__Sound__TURNSTILE, error, "TURNSTILE sound ID mismatch"
.assert SoundBank__SOUND_FLOWER = SoundDriver__Sound__FLOWER, error, "FLOWER sound ID mismatch"
.assert SoundBank__SOUND_WARNING = SoundDriver__Sound__WARNING, error, "WARNING sound ID mismatch"
.assert SoundBank__SOUND_PICKUP = SoundDriver__Sound__PICKUP, error, "PICKUP sound ID mismatch"
.assert SoundBank__SOUND_SKULL = SoundDriver__Sound__SKULL, error, "SKULL sound ID mismatch"
.assert SoundBank__SOUND_LEVEL_START = SoundDriver__Sound__LEVEL_START, error, "LEVEL_START sound ID mismatch"
.assert SoundBank__SOUND_DEAD = SoundDriver__Sound__DEAD, error, "DEAD sound ID mismatch"
.assert SoundBank__SOUND_VEGETABLE = SoundDriver__Sound__VEGETABLE, error, "VEGETABLE sound ID mismatch"
.assert SoundBank__SOUND_FANFARE = SoundDriver__Sound__FANFARE, error, "FANFARE sound ID mismatch"
.assert SoundBank__SOUND_SPECIAL = SoundDriver__Sound__SPECIAL, error, "SPECIAL sound ID mismatch"
.assert SoundBank__SOUND_SILENCE = SoundDriver__Sound__SILENCE, error, "SILENCE sound ID mismatch"
.assert SoundBank__SOUND_LETTERS = SoundDriver__Sound__LETTERS, error, "LETTERS sound ID mismatch"
