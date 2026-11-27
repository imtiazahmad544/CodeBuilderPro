import test from 'node:test';
import assert from 'node:assert/strict';
import {
  AUDIO_VIZ_QUADRANT_OPTIONS,
  AUDIO_VIZ_STYLE_OPTIONS,
  CAPTION_POSITION_OPTIONS,
  CAPTION_SIZE_OPTIONS,
  CAPTION_STYLE_OPTIONS,
  COLOR_FILTER_OPTIONS,
  SIDE_SIZE_OPTIONS,
  VISUAL_EFFECT_OPTIONS,
  computePredictedTotalSec,
  estimateEntryDurationSec,
  getVoicesForEngine,
  resolveSettingPrecedence,
  validateScriptEntries,
} from './pipelineRules';

test('widget overrides always win over config.json and defaults', () => {
  const { resolved, sources } = resolveSettingPrecedence(
    {
      resolution: '1080p',
      caption_word_color: 'cyan',
      caption_style: 'word_spotlight',
      audio_viz_enabled: true,
      color_filter: 'cinematic',
      visual_effect: 'beating',
    },
    { resolution: '720p', caption_word_color: 'purple', transition: 'none' },
  );
  assert.equal(resolved.resolution, '1080p');
  assert.equal(sources.resolution, 'widget');
  assert.equal(resolved.caption_word_color, 'cyan');
  assert.equal(resolved.caption_style, 'word_spotlight');
  assert.equal(resolved.audio_viz_enabled, true);
  assert.equal(resolved.color_filter, 'cinematic');
  assert.equal(resolved.visual_effect, 'beating');
  assert.equal(sources.caption_word_color, 'widget');
  assert.equal(resolved.transition, 'none');
  assert.equal(sources.transition, 'config.json');
  assert.equal(sources.caption_font, 'default');
});

test('expanded caption styles, positions, sizes, equalizer, effects, and filters catalogs match spec', () => {
  assert.equal(CAPTION_STYLE_OPTIONS.length, 6);
  assert.equal(CAPTION_POSITION_OPTIONS.length, 9);
  assert.equal(CAPTION_SIZE_OPTIONS.length, 5);
  assert.equal(SIDE_SIZE_OPTIONS.length, 6);
  assert.equal(AUDIO_VIZ_QUADRANT_OPTIONS.length, 4);
  assert.equal(AUDIO_VIZ_STYLE_OPTIONS.length, 3);
  assert.equal(VISUAL_EFFECT_OPTIONS.length, 11); // none + 10 effects
  assert.equal(COLOR_FILTER_OPTIONS.length, 13); // none + 12 filters
});

test('chatterbox voice list gates voice_ref.wav availability cleanly and appends ref_voices', () => {
  const withoutRef = getVoicesForEngine('chatterbox', false);
  assert.equal(withoutRef[0].value, 'default');
  assert.equal(withoutRef[1].disabled, true);

  const withRef = getVoicesForEngine('chatterbox', true, [
    {
      id: 'german/female_tanja',
      relative_path: 'ref_voices/german/female_tanja.wav',
      language: 'german',
      language_label: 'German',
      gender: 'female',
      speaker: 'Tanja',
      duration_sec: 15.0,
    },
  ]);
  assert.equal(withRef[1].disabled, false);
  assert.equal(withRef.length, 3);
  assert.equal(withRef[2].value, 'ref_voices/german/female_tanja.wav');
  assert.match(withRef[2].label, /German · Female — Tanja/);
});

test('duration estimation and transition overlap math', () => {
  const d1 = estimateEntryDurationSec('', 0.0, true);
  assert.equal(d1, 1.0);
  const d2 = estimateEntryDurationSec('', 0.5, false, 1.0, 0.15);
  assert.equal(d2, 1.65);

  const totalFade = computePredictedTotalSec([d1, d2], 'fade');
  assert.equal(totalFade, 2.35);
  const totalNone = computePredictedTotalSec([d1, d2], 'none');
  assert.equal(totalNone, 2.65);
});

test('script entry validation catches missing image, invalid animation, and bad hold', () => {
  const errs = validateScriptEntries(
    [
      { image: '1.jpg', text: 'Ok', animation: 'zoom_in', hold: 0 },
      { image: '99.jpg', text: 'Bad', animation: 'spin_wildly', hold: 4.5 },
    ],
    ['1.jpg', '2.png'],
  );
  assert.equal(errs.length, 3);
});

