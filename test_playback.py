import unittest
from unittest.mock import patch
from threading import Event
from display import live_show
from timeline import plan
from scrub import render_frame
from PIL import Image
from pathlib import Path
from tempfile import TemporaryDirectory
from clip_transform import DEFAULT
from motion import defaults


class PlaybackTests(unittest.TestCase):
    def test_status_burst(self):
        import socket
        from display import packet, Display, monitor_status

        a, b = socket.socketpair()
        with a, b:
            fan = Display()
            fan.s = a
            stop = Event()
            states = []
            stream = packet(53, bytes([0, 1])) + packet(20) + packet(53, bytes([0, 2]))
            fan.buf = stream[:5]
            b.sendall(stream[5:])

            def report(state, at):
                states.append(state)
                stop.set()

            monitor_status(fan, stop, report)
            self.assertEqual(states, [(0, 2)])

    def test_animated_blocks(self):
        from layer_filters import PIXELATE
        import subprocess
        from timeline import build
        from imageio_ffmpeg import get_ffmpeg_exe

        with TemporaryDirectory() as folder:
            path = Path(folder) / "bars.png"
            im = Image.new("RGB", (450, 450), "red")
            im.paste("blue", (225, 0, 450, 450))
            im.save(path)

            def bars(start, end, mode):
                return [
                    (
                        str(path),
                        1.2,
                        0,
                        0,
                        0,
                        0,
                        *DEFAULT,
                        PIXELATE,
                        start,
                        mode,
                        0.5,
                        end,
                    )
                ]

            def sample(items, t):
                return (
                    render_frame(items, plan(items)[0], t, True, "black")
                    .pixelColor(320, 336)
                    .blue()
                )

            for mode, t in [(1, 1), (2, 0.4), (3, 0.5)]:
                self.assertGreater(sample(bars(1, 64, mode), t), 45)
                self.assertLess(sample(bars(64, 1, mode), t), 10)
            items = bars(1, 64, 3)
            self.assertLess(sample(items, 1), 10)
            out = Path(folder) / "pixel.mp4"
            build(items, True, out)
            for t in (0, 0.5, 1):
                raw = subprocess.check_output(
                    [
                        get_ffmpeg_exe(),
                        "-v",
                        "error",
                        "-ss",
                        str(t),
                        "-i",
                        str(out),
                        "-frames:v",
                        "1",
                        "-pix_fmt",
                        "rgb24",
                        "-f",
                        "rawvideo",
                        "pipe:1",
                    ]
                )
                actual = Image.frombytes("RGB", (672, 672), raw).getpixel((320, 336))[2]
                self.assertLess(abs(actual - sample(items, t)), 20)

    def test_dissolve_tracks_pixel_grid(self):
        from layer_filters import filters, PIXELATE, DISSOLVE, MODES, PATTERNS
        from imageio_ffmpeg import get_ffmpeg_exe
        import subprocess

        def frames(effects, skip, count):
            vf = (
                "format=rgba"
                + filters(effects, 672, 2, 20, skip)
                + ",format=rgba,alphaextract"
            )
            self.assertEqual(vf.count(",pixelize"), 1)
            return subprocess.check_output(
                [
                    get_ffmpeg_exe(),
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=white:s=144x144:r=20",
                    "-vf",
                    vf,
                    "-frames:v",
                    str(count),
                    "-pix_fmt",
                    "gray",
                    "-f",
                    "rawvideo",
                    "-",
                ]
            )

        checker = tuple(PATTERNS).index("Checkerboard") * len(MODES)
        dissolve = (DISSOLVE, 50, checker, 1, 3)
        for start, end in [(24, 8), (8, 24)]:
            stack = [(PIXELATE, start, 3, 0.4, end), dissolve]
            data = frames(stack, 0, 17)
            for i in range(17):
                block = start + (end - start) * min(i, 16 - i) // 8
                mask = data[i * 144**2 : (i + 1) * 144**2]
                for y in (0, 15, 53, 143):
                    self.assertEqual(
                        mask[y * 144 : (y + 1) * 144],
                        bytes(
                            255 * ((x // block + y // block) % 2) for x in range(144)
                        ),
                    )
                if i in (3, 8, 11):
                    self.assertEqual(frames(stack, i, 1), mask)
        fixed = frames([(PIXELATE, 18, 0, 0, 0), dissolve], 0, 1)
        self.assertEqual(fixed[:36], bytes(18) + bytes([255]) * 18)

    def test_removal_patterns(self):
        from layer_filters import PATTERNS, MODES, DISSOLVE
        from handles import read_image
        from motion import valid_motion

        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "test.png")
            Image.new("RGBA", (144, 144), "white").save(path)
            seen = set()
            for i, name in enumerate(PATTERNS):
                settings = (DISSOLVE, 50, i * len(MODES), 1, 6)
                self.assertTrue(valid_motion(settings))
                image = read_image(path, 0, settings, 144, 1)
                mask = tuple(
                    image.pixelColor(x, y).alpha()
                    for x in range(3, 144, 6)
                    for y in range(3, 144, 6)
                )
                self.assertEqual(set(mask), {0, 255}, name)
                if name == "Clock":
                    # A half-turn covers exactly the same half as Wipe left.
                    quarter = read_image(
                        path, 0, (DISSOLVE, 25, i * len(MODES), 1, 6), 144, 1
                    )
                    self.assertEqual(quarter.pixelColor(100, 25).alpha(), 0)
                    self.assertEqual(quarter.pixelColor(100, 110).alpha(), 255)
                else:
                    self.assertFalse(mask in seen, name)
                seen.add(mask)
                if name == "Checkerboard":
                    self.assertEqual(mask[:4], (0, 255, 0, 255))
                if name == "Explode":
                    self.assertEqual(image.pixelColor(72, 72).alpha(), 0)
                    self.assertEqual(image.pixelColor(0, 0).alpha(), 255)
            self.assertFalse(
                valid_motion((DISSOLVE, 50, len(PATTERNS) * len(MODES), 1, 6))
            )

    def test_color_dissolve(self):
        from layer_filters import COLOR_DISSOLVE
        from motion import valid_motion
        from composition import sequence_item
        from timeline import build
        from handles import read_image
        from cutout import keyed, distances

        with TemporaryDirectory() as folder:
            p = str(Path(folder) / "color.png")
            image = Image.new("RGBA", (450, 450), "red")
            image.paste("blue", (300, 0, 450, 450))
            image.paste((218, 0, 0, 255), (150, 0, 300, 450))
            image.save(p)
            effect = (COLOR_DISSOLVE, 0xFF0000, 12, 0.5, 1)
            self.assertTrue(valid_motion(effect))
            for invalid in [
                (COLOR_DISSOLVE, -1, 12, 0, 1),
                (COLOR_DISSOLVE, 0x1000000, 12, 0, 1),
                (COLOR_DISSOLVE, 0, 256, 0, 1),
                (COLOR_DISSOLVE, 0, 12, -1, 1),
                (COLOR_DISSOLVE, 0, 12, 0, 0),
            ]:
                self.assertFalse(valid_motion(invalid))
            match = keyed(image, distances(image, (255, 0, 0)), 12)
            item = sequence_item(
                p, [2, 0, 0, 0], [], None, {"stack": [["Key", effect]]}
            )

            def sample(t):
                return render_frame([item], plan([item])[0], t, True, "black")

            for t in (0, 0.45, 0.5):
                self.assertEqual(sample(t).pixelColor(175, 275).red(), 255)
            mid = sample(1)
            removed = sum(
                mid.pixelColor(x, y).red() < 40
                for x in range(140, 220)
                for y in range(200, 260)
            )
            self.assertTrue(1900 < removed < 2900, removed)
            final = sample(1.5)
            self.assertLess(final.pixelColor(175, 275).red(), 3)
            self.assertAlmostEqual(
                final.pixelColor(336, 275).red(),
                218 * match.getpixel((220, 130))[3] / 255,
                delta=3,
            )
            self.assertGreater(final.pixelColor(485, 275).blue(), 250)
            video = build([item], True, Path(folder) / "baked.mp4")
            self.assertGreater(
                read_image(str(video), 0.25).pixelColor(416, 655).red(), 240
            )
            self.assertLess(read_image(str(video), 1.75).pixelColor(416, 655).red(), 12)
            self.assertGreater(
                read_image(str(video), 1.75).pixelColor(1154, 655).blue(), 240
            )

    def test_motion_path_render(self):
        from motion import MOTION_PATH, pack, motions, valid_motion
        from composition import sequence_item
        from timeline import build
        from handles import read_image

        with TemporaryDirectory() as folder:
            red, blue = [str(Path(folder) / (c+".png")) for c in ("red", "blue")]
            for name, color in [(red, "red"), (blue, "blue")]:
                Image.new("RGB", (60, 60), color).save(name)
            def path(curved, repeat=0):
                return (MOTION_PATH, 2, curved, repeat, 3, .5,
                        0, 0, 0, -120, 140, 0, 0, 120, 140, 100, 0, 30)

            self.assertTrue(valid_motion(path(1)))
            self.assertFalse(valid_motion(path(0)[:-1]))
            effects = [path(1), (*defaults(1), .1), path(0)]
            self.assertEqual(motions(pack(effects)), effects)
            with self.assertRaises(ValueError):
                motions(path(1)[:-1])

            def single(curved, repeat=0):
                return [sequence_item(red, [4,0,0,0,0,.1,0,0,0,0,0,*path(curved,repeat)], [])]
            def frame(items, t):
                return render_frame(items, plan(items)[0], t, True, "#000000")

            direct = single(0)
            curved = single(1)
            for seq in [direct, curved]:
                for t, x, y in ((.25,336,336), (1.5,476,336), (3,476,436)):
                    self.assertGreater(frame(seq,t).pixelColor(x,y).red(), 220)
            self.assertGreater(frame(direct,1).pixelColor(406,336).red(),220)
            self.assertGreater(frame(curved,1).pixelColor(406,246).red(),220)
            self.assertLess(frame(curved,1).pixelColor(406,336).red(),20)
            self.assertGreater(frame(single(0,1),3).pixelColor(406,336).red(),220)
            self.assertGreater(frame(single(0,2),3).pixelColor(476,386).red(),220)
            group = [sequence_item(red,[4,0,0,0,0,.1,-60,0,0,0,0],
                         [[blue,[0,.1,60,0,0,0,0],None]], "#000000",
                         {"stack":[["Route",list(path(1))]]})]
            for t, x, y in ((.25,336,336), (1,406,246), (2.5,476,436)):
                pic = frame(group,t)
                self.assertGreater(pic.pixelColor(x-60,y).red(),220)
                self.assertGreater(pic.pixelColor(x+60,y).blue(),220)
            output = build(group, True, Path(folder)/"animated.mp4")
            pic = read_image(str(output),1)
            for x, color in ((346, "red"), (466, "blue")):
                pixel = pic.pixelColor(round(x*pic.width()/672),round(246*pic.height()/672))
                self.assertGreater(getattr(pixel,color)(),200)

    def test_group_composite(self):
        from composition import sequence_item
        from motion import MOTION_PATH
        from layer_filters import OPACITY
        from timeline import build
        from handles import read_image

        with TemporaryDirectory() as folder:
            files = []
            for c in ("red","green","blue"):
                p = Path(folder)/(c+".png")
                Image.new("RGB",(60,60),c).save(p)
                files.append(str(p))
            group = dict(name="Pair",members=[1,2],stack=[
                ["Fade",[OPACITY,50,0,0,0]],
                ["Slide",[MOTION_PATH,1,0,0,2,0,0,0,0,0,150,0,0,0]]])
            items = [sequence_item(files[0],[2,0,0,0],[
                [p,[0,.25,0,0,0,0,0],None] for p in files[1:]],"#000000",{"groups":[group]})]
            for t, x, outside in [(0,336,486),(1.5,486,336)]:
                frame = render_frame(items,plan(items)[0],t,True,"#000000")
                pixel = frame.pixelColor(x,336)
                self.assertAlmostEqual(pixel.red(),128,delta=4)
                self.assertAlmostEqual(pixel.blue(),128,delta=4)
                self.assertLess(pixel.green(),5)
                self.assertGreater(frame.pixelColor(outside,336).red(),245)
            video = build(items, True, Path(folder)/"group.mp4")
            frame = read_image(str(video),1.5)
            self.assertGreater(frame.pixelColor(800,800).red(),235)
            pixel = frame.pixelColor(round(486*frame.width()/672),800)
            self.assertAlmostEqual(pixel.blue(),128,delta=10)
            self.assertAlmostEqual(pixel.red(),128,delta=10)
            self.assertLess(pixel.green(),8)

    def test_nested_composite(self):
        from composition import sequence_item
        from layer_filters import OPACITY
        with TemporaryDirectory() as folder:
            files = []
            for c in ("red","green","blue","white"):
                p = Path(folder)/(c+".png")
                Image.new("RGB",(60,60),c).save(p)
                files.append(str(p))
            # Parent and child share the same first index. The white sibling
            # sits away from the center and only inherits the parent opacity.
            groups = [dict(name="Group",members=ids,stack=[["",[OPACITY,50,0,0,0]]])
                      for ids in ([1,2,3],[1,2])]
            for order in (groups,groups[::-1]):
                items = [sequence_item(files[0],[2,0,0,0],[
                    [p,[0,.2,x,0,0,0,0],None] for p,x in zip(files[1:],(0,0,180))],
                    "#000000",{"groups":order})]
                img = render_frame(items,plan(items)[0],0,True,"#000000")
                self.assertAlmostEqual(img.pixelColor(336,336).blue(),64,delta=5)
                self.assertAlmostEqual(img.pixelColor(516,336).blue(),128,delta=5)

    def test_zoom_and_disappear(self):
        from composition import sequence_item
        from motion import ZOOM_IN, ZOOM_OUT, ZOOM_BOTH, pack
        from timeline import build
        from handles import read_image
        with TemporaryDirectory() as folder:
            paths = []
            for color in ("red", "blue"):
                p = Path(folder)/(color+".png")
                Image.new("RGB",(80,80),color).save(p)
                paths.append(str(p))
            def clip(effect):
                tail = [0,.2,0,0,0,0,0,*pack([effect])]
                return [sequence_item(paths[0],[2,0,0,0],[[paths[1],tail,None]],"#000000")]
            def blue(items,t,x=336):
                return render_frame(items,plan(items)[0],t,True,"#000000").pixelColor(x,336).blue()
            items = clip((ZOOM_IN,-1000,100,1100,1,.25))
            self.assertLess(blue(items,.2,500),10)
            self.assertGreater(blue(items,.75,500),240)
            self.assertGreater(blue(items,1.2),240)
            self.assertLess(blue(items,1.25),10)
            self.assertLess(blue(items,1.8),10)
            video = build(items, True, Path(folder)/"zoom.mp4")
            for t, visible in ((1,True),(1.5,False)):
                image = read_image(str(video),t)
                center = image.pixelColor(image.width()//2,image.height()//2)
                self.assertGreater(center.blue() if visible else center.red(),230)
            self.assertLess(blue(clip((ZOOM_OUT,-100,0,100,0)),1.1),10)
            for kind in (ZOOM_BOTH,1):
                items = clip((kind,-400,50,250,0))
                self.assertLess(blue(items,0,410),10)
                self.assertGreater(blue(items,.5,410),240)
                self.assertEqual(blue(items,1.5,410)>128,kind==1)

    def test_zoom_modes(self):
        from composition import sequence_item
        from motion import ZOOM_IN, ZOOM_OUT, ZOOM_BOTH
        with TemporaryDirectory() as folder:
            path = Path(folder)/"zoom.png"
            Image.new("RGB",(60,60),"white").save(path)
            for kind, expected in [(ZOOM_IN,[1,1,1]),(ZOOM_OUT,[-1,-1,-1]),
                                   (ZOOM_BOTH,[1,0,0]),(1,[1,0,1]),(2,[-1,0,-1])]:
                items = [sequence_item(str(path),[5,0,0,0,0,.3,0,0,0,0,0,kind,.5,45,100,450],[])]
                for t, state in zip((1,2,3),expected):
                    img = render_frame(items,plan(items)[0],t,True,"#000000")
                    self.assertEqual(img.pixelColor(420,336).red()>128,state==1)
                    self.assertEqual(img.pixelColor(390,336).red()>128,state!=-1)

    def test_delayed_stack(self):
        from motion import ROTATE, defaults, pack
        from layer_filters import INVERT, PIXELATE, DISSOLVE
        from timeline import build
        from handles import read_image
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "stripe.png")
            Image.new("RGB", (120, 40), "red").save(path)
            effects = pack([(*defaults(ROTATE), .5), (*defaults(INVERT), 1.25)])
            items = [(path, 2, 0, 0, 0, 0, *DEFAULT, *effects)]
            def frame(t):
                return render_frame(items, plan(items)[0], t, True, "black")
            self.assertGreater(frame(.4).pixelColor(490, 336).red(), 230)
            self.assertLess(frame(.4).pixelColor(336, 490).red(), 20)
            self.assertGreater(frame(1.2).pixelColor(336, 490).red(), 230)
            self.assertGreater(frame(1.5).pixelColor(336, 490).blue(), 230)
            out = Path(folder) / "timed.mp4"
            build(items, True, out)
            self.assertGreater(read_image(str(out), .4).pixelColor(800, 800).red(), 210)
            self.assertGreater(read_image(str(out), 1.5).pixelColor(800, 800).blue(), 210)
            effects = pack([(PIXELATE, 32, 1, 1, 2, .25), (DISSOLVE, 100, 2, .5, 6, .75)])
            items = [(path, 2, 0, 0, 0, 0, *DEFAULT, *effects)]
            self.assertGreater(frame(.7).pixelColor(336, 336).red(), 220)
            self.assertLess(frame(1.4).pixelColor(336, 336).red(), 20)

    def test_timed_opacity(self):
        from layer_filters import OPACITY
        from motion import pack, valid_motion
        from composition import sequence_item
        from timeline import build
        from handles import read_image

        with TemporaryDirectory() as folder:
            paths=[]
            for color in ("red","blue"):
                p=Path(folder)/(color+".png")
                Image.new("RGB",(48,48),color).save(p)
                paths.append(str(p))
            for mode, expected in enumerate((
                [0,50,100,100,100,100], [100,50,0,0,0,0],
                [0,50,100,50,0,0], [100,50,0,50,100,100],
                [0,50,100,50,0,50]),1):
                effect=(OPACITY,100,0,.5,0,.25,mode,.5 if mode>=3 else 0)
                self.assertTrue(valid_motion(effect))
                tail=[0,*DEFAULT,*pack([effect])]
                items=[sequence_item(paths[0],[2.5,0,0,0],[[paths[1],tail,None]])]
                for t, pct in zip((0,.5,1,1.5,1.75,2),expected):
                    img=render_frame(items,plan(items)[0],t,True,"#000000")
                    self.assertAlmostEqual(img.pixelColor(336,336).blue(),255*pct/100,delta=4,msg=(mode,t))
                if mode == 3:
                    video=build(items, True, Path(folder)/"fade.mp4")
                    for t, pct in ((0,0),(.5,50),(1,100),(1.5,50),(2,0)):
                        img=read_image(str(video),t)
                        pixel=img.pixelColor(img.width()//2,img.height()//2)
                        self.assertAlmostEqual(pixel.blue(),255*pct/100,delta=10,msg=t)

    def test_independent_fade_times(self):
        from layer_filters import OPACITY
        from motion import pack, motions, valid_motion
        from composition import sequence_item
        from timeline import build
        from handles import read_image
        with TemporaryDirectory() as folder:
            path = Path(folder)/"fade.png"
            Image.new("RGB",(80,80),"white").save(path)
            for mode,samples in (
                (3,[(0,0),(.5,128),(.75,255),(1,255),(1.5,128),(2,0)]),
                (4,[(0,255),(.75,128),(1.25,0),(1.5,0),(1.75,128),(2,255)]),
                (5,[(.5,128),(1.5,128),(2,0),(2.25,128),(2.5,255)]),
            ):
                row=(OPACITY,100,0,.5,0,.25,mode,.25,1)
                self.assertTrue(valid_motion(row))
                self.assertFalse(valid_motion((*row[:8],0)))
                self.assertEqual(motions(pack([row])),[row])
                items=[sequence_item(str(path),[3,0,0,0,0,*DEFAULT,*pack([row])],[])]
                for t,expected in samples:
                    img=render_frame(items,plan(items)[0],t,True,"#000000")
                    self.assertAlmostEqual(img.pixelColor(336,336).red(),expected,delta=4,msg=(mode,t))
                if mode==4:
                    video=build(items, True, Path(folder)/"asymmetric.mp4")
                    for t,expected in samples:
                        img=read_image(str(video),t)
                        self.assertAlmostEqual(img.pixelColor(img.width()//2,img.height()//2).red(),
                                               expected,delta=10,msg=t)

    def test_fade_filter_frames(self):
        from layer_filters import FILTERS, DISSOLVE, PIXELATE, COLOR_DISSOLVE, filters
        from motion import valid_motion, pack, motions
        import subprocess
        from imageio_ffmpeg import get_ffmpeg_exe
        for k, info in FILTERS.items():
            for mode in range(1,6):
                row=(k,info[3],0,.5,0,.25,mode,.25 if mode>=3 else 0)
                if k==DISSOLVE:
                    row=(k,100,3,.5,4,*row[5:])
                if k==PIXELATE:
                    row=(k,1,0,.5,12,*row[5:])
                if k==COLOR_DISSOLVE:
                    row=(k,0xFF0000,12,.25,.5,0,*row[6:])
                self.assertTrue(valid_motion(row))
                self.assertEqual(motions(pack([row])),[row])
                vf=filters([row],672,2,4)
                data=subprocess.check_output([get_ffmpeg_exe(),"-loglevel","error",
                    "-f","lavfi","-i","color=red:s=48x48:r=4:d=2,format=rgba,drawbox=x=21:y=0:w=4:h=48:color=blue:t=fill",
                    "-vf","format=rgba"+vf,"-pix_fmt","rgba","-f","rawvideo","-"])
                size=48*48*4
                first=data[:size]
                peak=data[3*size:4*size]
                self.assertNotEqual(first,peak,(k,mode))
                if mode>=3:
                    self.assertEqual(first,data[6*size:7*size],(k,mode))

    def test_layer_filters(self):
        from layer_filters import FILTERS, DISSOLVE, PIXELATE
        from handles import read_image
        from motion import defaults

        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "image.png")
            im = Image.new("RGBA", (450, 450), "red")
            im.paste("blue", (225, 0, 450, 450))
            im.paste((0, 0, 0, 0), (0, 0, 30, 30))
            im.save(path)
            for k in FILTERS:
                image = read_image(path, 0, defaults(k), 450, 3)
                self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
            for size in [4, 32]:
                dissolved = read_image(path, 0, (DISSOLVE, 50, 0, 1, size), 450, 3)
                edges = [
                    x
                    for x in range(1, 450)
                    if dissolved.pixelColor(x, 160).alpha()
                    != dissolved.pixelColor(x - 1, 160).alpha()
                ]
                self.assertTrue(edges)
                self.assertTrue(all(x % size == 0 for x in edges))
                mosaic = read_image(path, 0, (PIXELATE, size, 0, 0, 0), 450, 3)
                self.assertEqual(
                    mosaic.pixelColor(224, 150), mosaic.pixelColor(224 + size - 1, 150)
                )
                self.assertNotEqual(
                    mosaic.pixelColor(224, 150), mosaic.pixelColor(224 + size, 150)
                )
            items = [(path, 3, 0, 0, 0, 0, *DEFAULT, *defaults(DISSOLVE))]
            for t, expected in ((0, False), (1, True), (2.95, False)):
                frame = render_frame(items, plan(items)[0], t, True, "black")
                self.assertEqual(frame.pixelColor(230, 300).red() > 200, expected)

    def test_transparency_and_motion_stack(self):
        from motion import ROTATE, defaults
        from timeline import build
        from composition import sequence_item
        from imageio_ffmpeg import get_ffmpeg_exe
        import subprocess

        with TemporaryDirectory() as folder:
            path = Path(folder) / "stripe.png"
            Image.new("RGB", (120, 40), "red").save(path)
            times = [
                2,
                0,
                0,
                0,
                0,
                *DEFAULT,
                *defaults(1),
                *defaults(ROTATE),
                *defaults(3),
            ]
            for extra in ([], [[str(path), [0, 0.2, 0, 0, 0, 0, 0], None]]):
                items = [sequence_item(str(path), times, extra, "clear")]
                frame = render_frame(items, plan(items)[0], 1, True, "black")
                self.assertGreater(frame.pixelColor(410, 70).red(), 200)
                self.assertLess(frame.pixelColor(300, 70).red(), 80)
                self.assertNotEqual(frame.pixelColor(5, 10), frame.pixelColor(22, 10))
            items = [sequence_item(str(path), times, [], "#000000")]
            self.assertLess(
                render_frame(items, plan(items)[0], 1, True, "clear")
                .pixelColor(5, 10)
                .red(),
                5,
            )
            out = Path(folder) / "render.mp4"
            build(
                [sequence_item(str(path), times, [], "clear")],
                True,
                out,
                padding="clear",
            )
            raw = subprocess.check_output(
                [
                    get_ffmpeg_exe(),
                    "-v",
                    "error",
                    "-ss",
                    "1",
                    "-i",
                    str(out),
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ]
            )
            im = Image.frombytes("RGB", (672, 672), raw)
            self.assertLess(max(im.getpixel((22, 10))), 6)
            self.assertGreater(im.getpixel((410, 70))[0], 200)

    def test_spiral_and_rotation_render(self):
        import subprocess
        from imageio_ffmpeg import get_ffmpeg_exe
        from timeline import build
        from motion import SPIRAL_BOTH

        with TemporaryDirectory() as folder:
            path = Path(folder) / "source.png"
            im = Image.new("RGB", (80, 80), "red")
            im.paste("blue", (40, 0, 80, 80))
            im.save(path)

            def clip(rpm):
                return [
                    (str(path), 4, 0, 0, 0, 0, *DEFAULT, SPIRAL_BOTH, 1, 1, 100, rpm)
                ]

            def frame(t, rpm=15):
                items = clip(rpm)
                return render_frame(items, plan(items)[0], t, True, "black")

            for t in (0, 3.95):
                self.assertLess(frame(t).pixelColor(336, 336).value(), 20)
            self.assertGreater(frame(1).pixelColor(336, 250).red(), 200)
            self.assertGreater(frame(1, 0).pixelColor(250, 336).red(), 200)
            out = Path(folder) / "out.mp4"
            build(clip(15), True, out)
            raw = subprocess.check_output(
                [
                    get_ffmpeg_exe(),
                    "-v",
                    "error",
                    "-ss",
                    "0.5",
                    "-i",
                    str(out),
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ]
            )
            actual = Image.frombytes("RGB", (672, 672), raw)
            expected = frame(0.5)
            for x, y in [(50, 336), (230, 336), (346, 336), (510, 336)]:
                for a, b in zip(
                    actual.getpixel((x, y)), expected.pixelColor(x, y).getRgb()
                ):
                    self.assertLess(abs(a - b), 25)

    def test_live_starts_first_cue_at_zero(self):
        entries = [("first", b"00000001", 10), ("second", b"00000002", 10)]
        stop = Event()
        progress = []

        def start(t, n, index):
            progress.append((t, n, index))
            stop.set()

        with patch("display.Display") as device:
            fan = device.return_value.__enter__.return_value
            fan.playlist.return_value = entries
            fan.playback.return_value = (0, 1)
            live_show(entries, [(entries[1][1], 10)], stop, start)
            self.assertEqual(progress, [(0, 2, 0)])
            self.assertEqual(fan.set_playback.call_args_list[0].args, (1, 2))
            self.assertEqual(fan.set_playback.call_args_list[-1].args, (1, 1))

    def test_scrub_crossfade(self):
        with TemporaryDirectory() as folder:
            paths = [str(Path(folder) / f"{color}.png") for color in ("red", "blue")]
            for path, color in zip(paths, ("red", "blue")):
                Image.new("RGB", (160, 160), color).save(path)
            items = [
                (paths[0], 2, 1, 0, 1, 0, *DEFAULT, *defaults(1)),
                (paths[1], 2, 0, 0, 0),
            ]
            clips, total = plan(items)
            for t, red, blue in [(0.5, 127, 0), (1.5, 127, 127), (total, 0, 255)]:
                c = render_frame(items, clips, t, True, "black").pixelColor(336, 336)
                self.assertAlmostEqual(c.red(), red, delta=4)
                self.assertAlmostEqual(c.blue(), blue, delta=4)

    def test_jump_during_show(self):
        from queue import SimpleQueue

        queue = SimpleQueue()
        entries = [(str(n), bytes([n]) * 8, 10) for n in (1, 2, 3)]
        stop = Event()
        trace = []

        def jump(t, n, index):
            trace.append((t, n, index))
            if index == 0:
                queue.put(2)
            else:
                stop.set()

        with patch("display.Display") as device:
            device.return_value.__enter__.return_value.playlist.return_value = entries
            device.return_value.__enter__.return_value.playback.return_value = (0, 1)
            live_show(entries, [(k, d) for _, k, d in entries], stop, jump, queue)
        self.assertEqual(trace, [(0, 1, 0), (20, 3, 2)])

    def test_test_live_restores_prior_loop(self):
        entries = [("old", b"00000001", 10), ("published", b"00000002", 45)]
        stop = Event()
        with patch("display.Display") as device:
            fan = device.return_value.__enter__.return_value
            fan.playlist.return_value = entries
            fan.playback.return_value = (1, 2)
            result = live_show(
                entries, [(entries[0][1], 5)], stop, lambda *_: stop.set()
            )
            self.assertEqual(result, (entries, (1, 2)))
            self.assertEqual(fan.set_playback.call_args_list[-1].args, (2, 2))

    def test_no_test_writes(self):
        from publication import stored_cues

        entries = [("A", b"12345678", 10)]
        path = "ms52://3132333435363738/A"
        plain = (path, 4, 0, 0, 0)
        with patch("publication.upload") as upload:
            self.assertEqual(stored_cues([plain], entries), [(b"12345678", 4)])
            for changed in [
                ("file.png", 3, 0, 0, 0),
                (path, 3, 1, 0, 0),
                (path, 3, 0, 0, 0, 1),
                (*plain, 0, 1.2),
            ]:
                with self.assertRaises(ValueError):
                    stored_cues([plain, changed], entries)
            upload.assert_not_called()

    def test_publish_appends_and_loops_without_deleting(self):
        from publication import publish_show, active_publication
        from library import Library, read_json

        before = [("A", b"12345678", 10)]
        after = before + [("New", b"87654321", 1)]
        with (
            TemporaryDirectory() as tmp,
            patch("publication.upload", return_value=(after, None)) as up,
            patch("publication.select_item", return_value=(1, 2)) as select,
        ):
            lib = Library(Path(tmp) / "Shows")
            path = Path(tmp) / "one.png"
            Image.new("RGB", (120, 120), "green").save(path)
            items = [(str(path), 1, 0, 0, 0)]
            project = {
                "name": "New",
                "fit": 0,
                "items": [[str(path), [1, 0, 0, 0], None]],
            }
            result = publish_show(lib, project, items, Path(tmp) / "out.mp4", before)
            self.assertEqual(up.call_count, 1)
            self.assertEqual(up.call_args.kwargs["expected"], before)
            select.assert_called_once_with(1, after, 2)
            local = read_json(active_publication(lib, *result))
            copied = Path(local["items"][0][0])
            self.assertNotEqual(copied, path)
            self.assertEqual(copied.read_bytes(), path.read_bytes())
            self.assertEqual(local["items"][0][1:], project["items"][0][1:])
            self.assertIsNone(active_publication(lib, after, (0, 1)))

    def test_remove_only_reviewed_entries(self):
        from unittest.mock import Mock, call
        from display import remove_entries, packet

        entries = [("A", b"12345678", 10), ("B", b"abcdefgh", 15)]
        for listings in [[entries, entries[:1], []], [entries, entries], [entries[:1]]]:
            fan = Mock()
            fan.playlist.side_effect = listings
            fan.receive.return_value = b"\x00"
            if len(listings) == 3:
                remove_entries(fan, entries, Mock())
            else:
                with self.assertRaises(ValueError):
                    remove_entries(fan, entries, Mock())
            self.assertEqual(
                fan.s.sendall.call_args_list,
                [call(packet(50, bytes([0, i]))) for i in (2, 1)][: len(listings) - 1],
            )

    def test_replace_before_transfer(self):
        import struct
        from transfer import upload
        from display import packet

        before = [("Show", b"12345678", 2)]
        after = [("Show", b"87654321", 2)]
        params = bytearray(76)
        struct.pack_into("<I", params, 4, 100)
        struct.pack_into("<HHH", params, 70, 638, 672, 672)
        with (
            patch("transfer.prepare", return_value=(b"header", 2)),
            patch("transfer.Display") as display,
            patch("transfer.socket.create_connection") as data,
            patch("transfer.secrets.token_hex", return_value="87654321"),
            patch("transfer.time.sleep"),
        ):
            fan = display.return_value.__enter__.return_value
            fan.params = params
            fan.playlist.side_effect = [before, before, before, [], after]
            fan.playback.side_effect = [(1, 1), (0, 1)]
            fan.receive.side_effect = [b"\0", b"\0", b"\xff"]
            kwargs = dict(
                name="Show",
                expected=before,
                expected_state=(0, 1),
                removing=lambda *_: None,
            )
            with self.assertRaisesRegex(ValueError, "Live show changed"):
                upload("dummy", 1, False, **kwargs)
            fan.s.sendall.assert_not_called()
            data.assert_not_called()
            self.assertEqual(upload("dummy", 1, False, **kwargs)[0], after)
            self.assertEqual(
                fan.s.sendall.call_args_list[0].args[0], packet(50, b"\0\1")
            )
