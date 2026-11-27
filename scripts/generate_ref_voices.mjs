#!/usr/bin/env node
import { MsEdgeTTS, OUTPUT_FORMAT } from '/tmp/tts_gen/node_modules/msedge-tts/dist/index.js';
import { execFile } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';

const execFileAsync = promisify(execFile);
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..');
const REF_VOICES_DIR = path.join(REPO_ROOT, 'ref_voices');
const TMP_DIR = '/tmp/ref_voices_raw';

const TARGET_DURATION_SEC = 15.0;
const SAMPLE_RATE = 24000;

const VOICE_SPECS = [
  // 1. GERMAN (de-DE) — 2 Female + 2 Male
  {
    language: 'german',
    languageLabel: 'German',
    languageCode: 'de',
    locale: 'de-DE',
    gender: 'female',
    speaker: 'Tanja',
    filename: 'female_tanja.wav',
    edgeVoice: 'de-DE-TanjaNeural',
    persona: 'Warm documentary narrator, clear High German diction',
    text: 'Wenn das erste Morgenlicht über den Dächern der Altstadt aufsteigt, erwacht eine ganz besondere Ruhe. Auf dem Kopfsteinpflaster hallen die frühen Schritte wider, während der Duft von frischem Kaffee und warmem Brot durch die stillen Gassen zieht.',
  },
  {
    language: 'german',
    languageLabel: 'German',
    languageCode: 'de',
    locale: 'de-DE',
    gender: 'female',
    speaker: 'Seraphina',
    filename: 'female_seraphina.wav',
    edgeVoice: 'de-DE-SeraphinaMultilingualNeural',
    persona: 'Expressive studio storyteller, silky modern cadence',
    text: 'Jede große Erfindung beginnt mit einer einfachen Frage, die zunächst niemand auszusprechen wagt. Im stillen Atelier verbinden sich präzises Handwerk und mutige Fantasie zu einer Idee, die den Alltag vieler Menschen nachhaltig verändert.',
  },
  {
    language: 'german',
    languageLabel: 'German',
    languageCode: 'de',
    locale: 'de-DE',
    gender: 'male',
    speaker: 'Christoph',
    filename: 'male_christoph.wav',
    edgeVoice: 'de-DE-ChristophNeural',
    persona: 'Deep authoritative baritone, measured broadcast tone',
    text: 'Hoch oben über den nebelverhangenen Alpengipfeln zeigt sich die Natur von ihrer kraftvollsten Seite. Zwischen schroffen Felswänden und klaren Bergseen spürt man sofort, wie vergänglich die Hektik der Großstadt wird, sobald der kalte Wind durch die weiten Täler streicht.',
  },
  {
    language: 'german',
    languageLabel: 'German',
    languageCode: 'de',
    locale: 'de-DE',
    gender: 'male',
    speaker: 'Florian',
    filename: 'male_florian.wav',
    edgeVoice: 'de-DE-FlorianMultilingualNeural',
    persona: 'Crisp contemporary voiceover, warm conversational authority',
    text: 'Moderne Architektur lebt vom gekonnten Zusammenspiel aus offenem Raum, natürlichem Licht und ehrlichen Materialien. Wenn Holz, Stein und klares Glas in ruhige Proportionen gebracht werden, entsteht ein Ort, an dem man augenblicklich tief durchatmen kann.',
  },

  // 2. RUSSIAN (ru-RU) — 2 Female + 2 Male
  {
    language: 'russian',
    languageLabel: 'Russian',
    languageCode: 'ru',
    locale: 'ru-RU',
    gender: 'female',
    speaker: 'Svetlana',
    filename: 'female_svetlana.wav',
    edgeVoice: 'ru-RU-SvetlanaNeural',
    persona: 'Classic Russian literary narrator, poised and melodic',
    text: 'Когда утренний туман медленно поднимается над спокойной северной рекой, весь город словно замирает в ожидании нового дня. В прозрачном воздухе отчетливо слышен далекий звон колоколов, а первые золотые лучи солнца мягко отражаются в тихой воде у старинной набережной.',
  },
  {
    language: 'russian',
    languageLabel: 'Russian',
    languageCode: 'ru',
    locale: 'ru-RU',
    gender: 'female',
    speaker: 'Elena',
    filename: 'female_elena.wav',
    edgeVoice: 'fr-FR-VivienneMultilingualNeural',
    persona: 'Velvet editorial storyteller, expressive warm phrasing',
    text: 'В каждом старинном театре есть особая тишина за несколько мгновений до поднятия занавеса. Зрители затаили дыхание, оркестр настраивает струны, и вот уже теплый свет рампы оживляет историю, которую невозможно забыть даже спустя долгие годы после спектакля.',
  },
  {
    language: 'russian',
    languageLabel: 'Russian',
    languageCode: 'ru',
    locale: 'ru-RU',
    gender: 'male',
    speaker: 'Artem',
    filename: 'male_artem.wav',
    edgeVoice: 'fr-FR-RemyMultilingualNeural',
    persona: 'Confident documentary host, resonant mid-baritone',
    text: 'Ночное небо над далекой обсерваторией открывает миллионы огней, каждый из которых хранит память о древних эпохах Вселенной. Когда телескоп наводится на далекую туманность, становится ясно, насколько удивительным и глубоким остается наш стремление понять устройство космоса.',
  },
  {
    language: 'russian',
    languageLabel: 'Russian',
    languageCode: 'ru',
    locale: 'ru-RU',
    gender: 'male',
    speaker: 'Maksim',
    filename: 'male_maksim.wav',
    edgeVoice: 'it-IT-GiuseppeMultilingualNeural',
    persona: 'Rich cinematic narrator, calm unhurried articulation',
    text: 'Путешествие через бескрайние сибирские леса всегда меняет привычное чувство времени. Под сенью вековых сосен слышен лишь ровный шелест ветра и тихий треск костра, а впереди открывается длинная дорога, ведущая к чистым озерам и заснеженным горным вершинам.',
  },

  // 3. JAPANESE (ja-JP) — 2 Female + 2 Male
  {
    language: 'japanese',
    languageLabel: 'Japanese',
    languageCode: 'ja',
    locale: 'ja-JP',
    gender: 'female',
    speaker: 'Nanami',
    filename: 'female_nanami.wav',
    edgeVoice: 'ja-JP-NanamiNeural',
    persona: 'Graceful Tokyo studio narrator, clear natural intonation',
    text: '静かな春の朝、京都の古い小道を歩いていると、石畳のすき間から柔らかな朝露の香りが漂ってきます。庭の苔を照らす淡い光と澄んだ水の音が、日常を忘れさせてくれます。',
  },
  {
    language: 'japanese',
    languageLabel: 'Japanese',
    languageCode: 'ja',
    locale: 'ja-JP',
    gender: 'female',
    speaker: 'Haruka',
    filename: 'female_haruka.wav',
    edgeVoice: 'en-US-EmmaMultilingualNeural',
    persona: 'Gentle narrative soprano, intimate audiobook feel',
    text: '海辺の小さな駅で電車を降りると、潮風とともに穏やかな波の音が心まで届きます。夕暮れ色に染まる水平線を眺めながら歩く帰り道は、忙しい季節の中の特別な時間になります。',
  },
  {
    language: 'japanese',
    languageLabel: 'Japanese',
    languageCode: 'ja',
    locale: 'ja-JP',
    gender: 'male',
    speaker: 'Keita',
    filename: 'male_keita.wav',
    edgeVoice: 'ja-JP-KeitaNeural',
    persona: 'Composed documentary narrator, steady Japanese cadence',
    text: '職人の工房では、何十年も受け継がれてきた道具と確かな技術が息づいています。木目を丁寧に見極め、わずかな手触りの違いを感じ取りながら仕上げられた器には温かな美しさがあります。',
  },
  {
    language: 'japanese',
    languageLabel: 'Japanese',
    languageCode: 'ja',
    locale: 'ja-JP',
    gender: 'male',
    speaker: 'Ren',
    filename: 'male_ren.wav',
    edgeVoice: 'en-US-BrianMultilingualNeural',
    persona: 'Warm thoughtful presenter, grounded calm resonance',
    text: '夜が更けた東京の高層階から見下ろすと、無数の街明かりがまるで地上の星座のように広がっています。それぞれの灯りの下で誰かの物語が静かに進んでいくと思うと、この大きな都市が少しだけ身近に感じられてきます。',
  },

  // 4. KOREAN (ko-KR) — 2 Female + 2 Male
  {
    language: 'korean',
    languageLabel: 'Korean',
    languageCode: 'ko',
    locale: 'ko-KR',
    gender: 'female',
    speaker: 'SunHi',
    filename: 'female_sunhi.wav',
    edgeVoice: 'ko-KR-SunHiNeural',
    persona: 'Polished Seoul broadcast narrator, bright articulate timbre',
    text: '이른 아침 한강 공원을 따라 천천히 걷다 보면, 강바람 사이로 은은한 햇살이 물결 위에 내려앉습니다. 도시의 바쁜 하루가 시작되기 전, 잠시 걸음을 멈추고 깊은 숨을 쉬는 이 순간이 하루를 부드럽게 바꾸어 줍니다.',
  },
  {
    language: 'korean',
    languageLabel: 'Korean',
    languageCode: 'ko',
    locale: 'ko-KR',
    gender: 'female',
    speaker: 'Jiyeon',
    filename: 'female_jiyeon.wav',
    edgeVoice: 'en-US-AvaMultilingualNeural',
    persona: 'Warm lifestyle storyteller, smooth contemporary tone',
    text: '비 오는 날 고요한 한옥 마루에 앉아 따뜻한 차 한 잔을 마시면, 처마 끝에서 떨어지는 빗방울 소리가 잔잔한 음악처럼 들려옵니다. 오래된 나무 향기와 차분한 공기가 어우러져 마음속 복잡한 생각들이 자연스럽게 맑아집니다.',
  },
  {
    language: 'korean',
    languageLabel: 'Korean',
    languageCode: 'ko',
    locale: 'ko-KR',
    gender: 'male',
    speaker: 'InJoon',
    filename: 'male_injoon.wav',
    edgeVoice: 'ko-KR-InJoonNeural',
    persona: 'Authoritative Korean documentary voice, deep clear resonance',
    text: '깊은 바다 아래로 내려갈수록 세상의 소음은 사라지고, 푸른 빛과 신비로운 생명체들의 움직임만이 남습니다. 인류가 아직 다 알지 못하는 심해의 기록은 지구의 역사를 새롭게 읽어 내는 소중한 열쇠가 되고 있습니다.',
  },
  {
    language: 'korean',
    languageLabel: 'Korean',
    languageCode: 'ko',
    locale: 'ko-KR',
    gender: 'male',
    speaker: 'Hyunsu',
    filename: 'male_hyunsu.wav',
    edgeVoice: 'ko-KR-HyunsuMultilingualNeural',
    fallbackEdgeVoice: 'en-US-BrianMultilingualNeural',
    persona: 'Modern studio narrator, natural balanced conversational poise',
    text: '좋은 디자인은 화려하게 눈에 띄기보다 사용자의 손끝에 자연스럽게 스며들 때 완성됩니다. 작은 선 하나와 재질의 온도까지 세심하게 고민한 결과물은 시간이 흐를수록 더욱 깊은 신뢰와 편안함을 전해 줍니다.',
  },

  // 5. FRENCH (fr-FR) — Premium Country #5 — 2 Female + 2 Male
  {
    language: 'french',
    languageLabel: 'French',
    languageCode: 'fr',
    locale: 'fr-FR',
    gender: 'female',
    speaker: 'Denise',
    filename: 'female_denise.wav',
    edgeVoice: 'fr-FR-DeniseNeural',
    persona: 'Parisian cinema narrator, refined and expressive cadence',
    text: 'Lorsque le soleil décline doucement sur les toits de Paris, une lumière dorée enveloppe les façades anciennes et les ponts de pierre. Les cafés s’animent d’un murmure chaleureux, tandis que la ville révèle toute sa poésie entre ombre douce et reflets sur la Seine.',
  },
  {
    language: 'french',
    languageLabel: 'French',
    languageCode: 'fr',
    locale: 'fr-FR',
    gender: 'female',
    speaker: 'Vivienne',
    filename: 'female_vivienne.wav',
    edgeVoice: 'fr-FR-VivienneMultilingualNeural',
    persona: 'Silky luxury brand voice, poised modern elegance',
    text: 'Dans les ateliers de haute parfumerie, chaque note florale ou boisée demande patience, justesse et mémoire sensorielle. Quelques gouttes d’essence suffisent parfois à faire ressurgir un jardin d’été, une brise marine ou l’émotion intacte d’un voyage lointain.',
  },
  {
    language: 'french',
    languageLabel: 'French',
    languageCode: 'fr',
    locale: 'fr-FR',
    gender: 'male',
    speaker: 'Henri',
    filename: 'male_henri.wav',
    edgeVoice: 'fr-FR-HenriNeural',
    persona: 'Classic French documentary baritone, calm literary gravitas',
    text: 'Au cœur des montagnes de Haute-Savoie, les premiers rayons du matin révèlent des crêtes enneigées d’une pureté saisissante. Le silence des grands espaces invite à ralentir le pas, à observer chaque détail du paysage et à retrouver le plaisir d’une véritable respiration.',
  },
  {
    language: 'french',
    languageLabel: 'French',
    languageCode: 'fr',
    locale: 'fr-FR',
    gender: 'male',
    speaker: 'Remy',
    filename: 'male_remy.wav',
    edgeVoice: 'fr-FR-RemyMultilingualNeural',
    persona: 'Dynamic modern storyteller, crisp studio warmth',
    text: 'L’architecture contemporaine cherche aujourd’hui un nouvel équilibre entre innovation technique et respect profond de l’environnement. En associant matériaux durables, lumière naturelle et volumes ouverts, les bâtisseurs imaginent des espaces vivants pensés pour traverser les générations.',
  },

  // 6. ITALIAN (it-IT) — Premium Country #6 — 2 Female + 2 Male
  {
    language: 'italian',
    languageLabel: 'Italian',
    languageCode: 'it',
    locale: 'it-IT',
    gender: 'female',
    speaker: 'Elsa',
    filename: 'female_elsa.wav',
    edgeVoice: 'it-IT-ElsaNeural',
    persona: 'Warm Milanese documentary voice, lyrical Italian phrasing',
    text: 'Camminando tra le colline della Toscana alle prime luci dell’alba, la nebbia sottile accarezza i filari di cipressi e gli antichi casali in pietra. Ogni dettaglio del paesaggio racconta secoli di storia, pazienza agricola e profondo amore per l’armonia naturale.',
  },
  {
    language: 'italian',
    languageLabel: 'Italian',
    languageCode: 'it',
    locale: 'it-IT',
    gender: 'female',
    speaker: 'Isabella',
    filename: 'female_isabella.wav',
    edgeVoice: 'it-IT-IsabellaNeural',
    persona: 'Intimate cultural narrator, velvety timbre and natural rhythm',
    text: 'Dentro una bottega di liuteria a Cremona, il profumo del legno stagionato accompagna ogni gesto preciso dell’artigiano. Sotto le sue mani esperte, una tavola di abete si trasforma lentamente in uno strumento capace di far vibrare le emozioni di un’intera sala da concerto.',
  },
  {
    language: 'italian',
    languageLabel: 'Italian',
    languageCode: 'it',
    locale: 'it-IT',
    gender: 'male',
    speaker: 'Diego',
    filename: 'male_diego.wav',
    edgeVoice: 'it-IT-DiegoNeural',
    persona: 'Charismatic Italian host, rich baritone articulation',
    text: 'Al tramonto, le acque della costiera amalfitana si tingono di riflessi ramati mentre le barche rientrano lentamente verso il porto. Lungo le terrazze sospese sul mare, il profumo dei limoni si mescola alla brezza serale regalando un’atmosfera semplicemente indimenticabile.',
  },
  {
    language: 'italian',
    languageLabel: 'Italian',
    languageCode: 'it',
    locale: 'it-IT',
    gender: 'male',
    speaker: 'Giuseppe',
    filename: 'male_giuseppe.wav',
    edgeVoice: 'it-IT-GiuseppeMultilingualNeural',
    persona: 'Refined studio narrator, modern conversational warmth',
    text: 'La grande cucina italiana nasce dall’incontro tra ingredienti semplici, stagionalità rigorosa e gesti tramandati in famiglia. Basta un filo d’olio nuovo su un pane ancora caldo per comprendere come la vera eleganza risieda sempre nell’autenticità dei sapori più puri.',
  },

  // 7. SPANISH (es-ES / es-MX) — Premium Country #7 — 2 Female + 2 Male
  {
    language: 'spanish',
    languageLabel: 'Spanish',
    languageCode: 'es',
    locale: 'es-ES',
    gender: 'female',
    speaker: 'Elvira',
    filename: 'female_elvira.wav',
    edgeVoice: 'es-ES-ElviraNeural',
    persona: 'Castilian documentary narrator, clear melodic poise',
    text: 'Al caer la tarde sobre los patios de Andalucía, el sonido tranquilo del agua en las fuentes de piedra refresca el aire cálido del verano. Entre muros encalados y naranjos en flor, la luz dorada invita a conversar sin prisas y a disfrutar cada instante con serenidad.',
  },
  {
    language: 'spanish',
    languageLabel: 'Spanish',
    languageCode: 'es',
    locale: 'es-ES',
    gender: 'female',
    speaker: 'Ximena',
    filename: 'female_ximena.wav',
    edgeVoice: 'es-ES-XimenaNeural',
    persona: 'Crisp contemporary Madrid voiceover, bright engaging energy',
    text: 'Cada fotografía tomada al amanecer guarda una historia irrepetible que dura apenas unos segundos antes de transformarse por completo. Saber esperar la luz adecuada, escuchar el silencio del entorno y encuadrar con paciencia convierte una simple escena en un recuerdo eterno.',
  },
  {
    language: 'spanish',
    languageLabel: 'Spanish',
    languageCode: 'es',
    locale: 'es-ES',
    gender: 'male',
    speaker: 'Alvaro',
    filename: 'male_alvaro.wav',
    edgeVoice: 'es-ES-AlvaroNeural',
    persona: 'Resonant Castilian narrator, authoritative broadcast style',
    text: 'Desde las cumbres más altas de los Pirineos, el horizonte se extiende como un océano de piedra y nubes en constante movimiento. Quien recorre estos senderos antiguos descubre pronto que la verdadera recompensa no está en la cima, sino en cada paso compartido en el camino.',
  },
  {
    language: 'spanish',
    languageLabel: 'Spanish',
    languageCode: 'es',
    locale: 'es-MX',
    gender: 'male',
    speaker: 'Jorge',
    filename: 'male_jorge.wav',
    edgeVoice: 'es-MX-JorgeNeural',
    persona: 'Warm Latin American studio narrator, rich cinematic delivery',
    text: 'En el corazón del desierto nocturno, lejos de cualquier ciudad luminosa, la Vía Láctea cruza el cielo con una claridad asombrosa. Mirar hacia arriba desde ese silencio inmenso nos recuerda nuestra profunda conexión con la historia del universo y la belleza del planeta.',
  },
];

async function synthesizeSingleSegment(edgeVoice, text) {
  const tts = new MsEdgeTTS();
  try {
    const buf = await Promise.race([
      (async () => {
        await tts.setMetadata(edgeVoice, OUTPUT_FORMAT.AUDIO_24KHZ_96KBITRATE_MONO_MP3);
        const { audioStream } = tts.toStream(text);
        const chunks = [];
        return await new Promise((resolve, reject) => {
          audioStream.on('data', (c) => chunks.push(c));
          audioStream.on('end', () => resolve(Buffer.concat(chunks)));
          audioStream.on('error', reject);
        });
      })(),
      new Promise((_, reject) => setTimeout(() => reject(new Error(`Synthesis timeout (${edgeVoice})`)), 12000)),
    ]);
    if (buf.length < 8000) {
      throw new Error(`Audio stream too small (${buf.length} bytes)`);
    }
    return buf;
  } finally {
    try {
      tts.close();
    } catch {
      // ignore close errors
    }
  }
}

async function synthesizeRawMp3(edgeVoice, text, outMp3, fallbackEdgeVoice = null) {
  const candidates = fallbackEdgeVoice ? [edgeVoice, edgeVoice, fallbackEdgeVoice] : [edgeVoice, edgeVoice, edgeVoice];
  let lastErr;
  for (let attempt = 0; attempt < candidates.length; attempt++) {
    const voiceToUse = candidates[attempt];
    try {
      const parts = text.split(/(?<=[.!?。])\s+/).map((s) => s.trim()).filter(Boolean);
      if (parts.length > 1 && (voiceToUse.includes('Hyunsu') || attempt > 0)) {
        const segFiles = [];
        for (let k = 0; k < parts.length; k++) {
          const segBuf = await synthesizeSingleSegment(voiceToUse, parts[k]);
          const segPath = `${outMp3}.part${k}.mp3`;
          fs.writeFileSync(segPath, segBuf);
          segFiles.push(segPath);
        }
        const listPath = `${outMp3}.concat.txt`;
        fs.writeFileSync(listPath, segFiles.map((p) => `file '${p}'`).join('\n') + '\n', 'utf-8');
        await execFileAsync('ffmpeg', ['-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', listPath, '-c', 'copy', outMp3]);
        for (const p of segFiles) fs.rmSync(p, { force: true });
        fs.rmSync(listPath, { force: true });
      } else {
        const buf = await synthesizeSingleSegment(voiceToUse, text);
        fs.writeFileSync(outMp3, buf);
      }
      return voiceToUse;
    } catch (err) {
      lastErr = err;
      await new Promise((r) => setTimeout(r, 300 * (attempt + 1)));
    }
  }
  throw lastErr;
}

async function probeDuration(filePath) {
  const { stdout } = await execFileAsync('ffprobe', [
    '-v', 'error',
    '-show_entries', 'format=duration',
    '-of', 'default=noprint_wrappers=1:nokey=1',
    filePath,
  ]);
  return parseFloat(stdout.trim());
}

async function convertToExact15sWav(rawMp3, outWav) {
  const rawDur = await probeDuration(rawMp3);
  if (!Number.isFinite(rawDur) || rawDur <= 1.0) {
    throw new Error(`Invalid raw duration ${rawDur} for ${rawMp3}`);
  }

  // Target active speech span ~14.55s inside an exact 15.00s clean mono 24kHz PCM16 WAV
  const targetSpeechSpan = 14.55;
  let tempo = rawDur / targetSpeechSpan;
  if (tempo < 0.78 || tempo > 1.38) {
    throw new Error(`Raw duration ${rawDur.toFixed(2)}s for ${outWav} is too far from 15s (tempo=${tempo.toFixed(2)})`);
  }
  if (rawDur >= 13.8 && rawDur <= 14.8) {
    tempo = 1.0;
  }

  const filterChain = [];
  if (Math.abs(tempo - 1.0) > 0.005) {
    filterChain.push(`atempo=${tempo.toFixed(5)}`);
  }
  filterChain.push('adelay=100|100');
  filterChain.push('loudnorm=I=-16:TP=-1.5:LRA=11');
  filterChain.push(`aresample=${SAMPLE_RATE}`);
  filterChain.push('apad');
  filterChain.push(`atrim=0:${TARGET_DURATION_SEC.toFixed(6)}`);
  filterChain.push('afade=t=out:st=14.88:d=0.12');

  fs.mkdirSync(path.dirname(outWav), { recursive: true });
  await execFileAsync('ffmpeg', [
    '-y',
    '-v', 'error',
    '-i', rawMp3,
    '-af', filterChain.join(','),
    '-ac', '1',
    '-ar', String(SAMPLE_RATE),
    '-c:a', 'pcm_s16le',
    outWav,
  ]);

  const finalDur = await probeDuration(outWav);
  return { rawDur, tempo, finalDur };
}

async function processSpec(spec, idx, total) {
  const relPath = `ref_voices/${spec.language}/${spec.filename}`;
  const outWav = path.join(REPO_ROOT, relPath);
  const rawMp3 = path.join(TMP_DIR, `${spec.language}_${spec.filename.replace('.wav', '.mp3')}`);

  let usedVoice = spec.edgeVoice;
  let rawDur;
  let tempo = 1.0;
  let finalDur;

  if (fs.existsSync(outWav) && fs.statSync(outWav).size >= 700000 && fs.existsSync(rawMp3) && fs.statSync(rawMp3).size >= 50000) {
    rawDur = await probeDuration(rawMp3);
    finalDur = await probeDuration(outWav);
    tempo = Number((rawDur / 14.55).toFixed(2));
  } else {
    usedVoice = await synthesizeRawMp3(spec.edgeVoice, spec.text, rawMp3, spec.fallbackEdgeVoice || null);
    const conv = await convertToExact15sWav(rawMp3, outWav);
    rawDur = conv.rawDur;
    tempo = conv.tempo;
    finalDur = conv.finalDur;
  }
  const sizeBytes = fs.statSync(outWav).size;

  console.log(
    `[${String(idx + 1).padStart(2, '0')}/${total}] ${relPath} (${usedVoice}) | raw=${rawDur.toFixed(2)}s tempo=${tempo.toFixed(2)}x -> ${finalDur.toFixed(2)}s (${(sizeBytes / 1024).toFixed(0)} KB)`
  );

  return {
    id: `${spec.language}/${spec.filename.replace('.wav', '')}`,
    relative_path: relPath,
    language: spec.language,
    language_label: spec.languageLabel,
    language_code: spec.languageCode,
    locale: spec.locale,
    gender: spec.gender,
    speaker: spec.speaker,
    persona: spec.persona,
    edge_voice: usedVoice,
    duration_sec: Number(finalDur.toFixed(3)),
    raw_speech_sec: Number(rawDur.toFixed(3)),
    sample_rate: SAMPLE_RATE,
    channels: 1,
    format: 'pcm_s16le',
    transcript: spec.text,
  };
}

async function main() {
  fs.mkdirSync(TMP_DIR, { recursive: true });
  fs.mkdirSync(REF_VOICES_DIR, { recursive: true });

  const manifestEntries = [];
  const batchSize = 4;
  for (let i = 0; i < VOICE_SPECS.length; i += batchSize) {
    const batch = VOICE_SPECS.slice(i, i + batchSize);
    const results = await Promise.all(
      batch.map((spec, j) => processSpec(spec, i + j, VOICE_SPECS.length))
    );
    manifestEntries.push(...results);
  }

  const manifest = {
    version: 1,
    generated_at: new Date().toISOString(),
    sample_rate: SAMPLE_RATE,
    channels: 1,
    target_duration_sec: TARGET_DURATION_SEC,
    languages: [...new Set(VOICE_SPECS.map((s) => s.language))],
    total_voices: manifestEntries.length,
    voices: manifestEntries,
  };

  fs.writeFileSync(path.join(REF_VOICES_DIR, 'manifest.json'), JSON.stringify(manifest, null, 2) + '\n', 'utf-8');
  fs.rmSync(TMP_DIR, { recursive: true, force: true });
  console.log(`\nDone! Generated ${manifestEntries.length} reference voices in ${REF_VOICES_DIR}`);
}

main().catch((err) => {
  console.error('Generation failed:', err);
  process.exit(1);
});
