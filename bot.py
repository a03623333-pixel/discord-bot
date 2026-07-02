import discord
from discord.ext import commands
import os
import json
import asyncio

# تحميل مكتبة opus (يجرب مسارات متعددة)
_OPUS_PATHS = [
    '/nix/store/0py9xncsn0s6vqxhvqblvhs2cqbb30s8-libopus-1.5.2/lib/libopus.so.0',
    'libopus.so.0',
    'libopus.so',
    '/usr/lib/x86_64-linux-gnu/libopus.so.0',
    '/usr/lib/libopus.so.0',
]
for _path in _OPUS_PATHS:
    try:
        discord.opus.load_opus(_path)
        if discord.opus.is_loaded():
            print(f"opus محمّل من: {_path}")
            break
    except Exception:
        continue
if not discord.opus.is_loaded():
    print("تحذير: فشل تحميل opus")

# تحميل كلمات الأغنية
with open('lyrics.json', encoding='utf-8') as f:
    LYRICS = json.load(f)  # [{"time": 7, "text": "..."}, ...]

SONG_DURATION = 70  # طول الأغنية بالثواني (0:00 → 1:10)

# إعدادات البوت
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# حجم الـ frame: 48000 Hz × 2 channel × 2 bytes × 20ms
FRAME_SIZE = 3840

# مهمة الكلمات الحالية (لإيقافها عند !طلع)
lyrics_task = None


class LoopingPCMAudio(discord.AudioSource):
    """يقرأ ملف PCM خام ويعيد تشغيله بشكل لا نهائي بدون أي subprocess."""
    def __init__(self, filename):
        self._file = open(filename, 'rb')

    def read(self):
        data = self._file.read(FRAME_SIZE)
        if len(data) < FRAME_SIZE:
            self._file.seek(0)
            data = self._file.read(FRAME_SIZE)
        return data

    def is_opus(self):
        return False

    def cleanup(self):
        try:
            self._file.close()
        except Exception:
            pass


async def send_lyrics_loop(channel: discord.TextChannel):
    """يرسل كلمات الأغنية في الشات بالتوقيت الصحيح ويكرر مع كل لوب."""
    try:
        while True:
            loop_start = asyncio.get_event_loop().time()
            for line in LYRICS:
                target = loop_start + line["time"]
                wait = target - asyncio.get_event_loop().time()
                if wait > 0:
                    await asyncio.sleep(wait)
                asyncio.create_task(channel.send(f"🎵 {line['text']}"))
            # انتظر باقي الـ 70 ثانية قبل اللوب التالي
            elapsed = asyncio.get_event_loop().time() - loop_start
            remaining = SONG_DURATION - elapsed
            if remaining > 0:
                await asyncio.sleep(remaining)
    except asyncio.CancelledError:
        pass


@bot.event
async def on_ready():
    print(f'تم تشغيل البوت بنجاح باسم: {bot.user}')


@bot.event
async def on_message(message):
    if message.author == bot.user:
        return

    if message.content.strip() == 'ش':
        try:
            await message.delete()
            with open('banner.png', 'rb') as f:
                picture = discord.File(f)
                await message.channel.send(file=picture)
        except discord.Forbidden:
            print("خطأ: البوت لا يملك صلاحية حذف الرسائل!")
        except FileNotFoundError:
            await message.channel.send("خطأ: ملف `banner.png` غير موجود!")

    await bot.process_commands(message)


@bot.command(name='د')
async def join_and_play(ctx, channel: discord.VoiceChannel):
    """يدخل الروم الصوتي ويشغل الأغنية مع عرض الكلمات في الشات."""
    global lyrics_task

    try:
        # اتصل بالروم الصوتي
        if ctx.voice_client is not None:
            await ctx.voice_client.move_to(channel)
            vc = ctx.voice_client
        else:
            vc = await channel.connect()

        if vc.is_playing():
            vc.stop()

        # شغّل الأغنية
        source = LoopingPCMAudio('song_cut.pcm')
        vc.play(source)

        await ctx.send(f'🎵 دخلت **{channel.name}** وبدأت تشغيل الأغنية!')

        # أوقف مهمة الكلمات القديمة إن وجدت
        if lyrics_task and not lyrics_task.done():
            lyrics_task.cancel()

        # أرسل الكلمات في شات الروم الصوتي نفسه
        lyrics_task = asyncio.create_task(send_lyrics_loop(channel))

    except discord.Forbidden:
        await ctx.send('خطأ: البوت لا يملك صلاحية الدخول لهذا الروم الصوتي!')
    except FileNotFoundError:
        await ctx.send('خطأ: ملف الأغنية غير موجود!')
    except Exception as e:
        import traceback
        traceback.print_exc()
        await ctx.send(f'حدث خطأ: {type(e).__name__}: {str(e)}')


@bot.command(name='طلع')
async def leave(ctx):
    """يخرج البوت من الروم الصوتي ويوقف الكلمات."""
    global lyrics_task

    if lyrics_task and not lyrics_task.done():
        lyrics_task.cancel()
        lyrics_task = None

    if ctx.voice_client is not None:
        await ctx.voice_client.disconnect()
        await ctx.send('👋 خرجت من الروم الصوتي.')
    else:
        await ctx.send('البوت مو داخل أي روم صوتي!')


bot.run(os.environ['DISCORD_TOKEN'])
