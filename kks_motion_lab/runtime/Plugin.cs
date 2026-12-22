using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using BepInEx;
using UnityEngine;
using Stopwatch = System.Diagnostics.Stopwatch;

namespace KksMotionLab
{
    [BepInPlugin("org.kksmotionlab.replay", "KKS Motion Lab", "0.2.0")]
    [BepInProcess("KoikatsuSunshine")]
    public sealed class Plugin : BaseUnityPlugin
    {
        const string Header = "outfit,ordinal,frame,bound,unmapped,ignored,renderers,changed,bodyVertices,bodyVisible,delta,hits,flat,ik";
        readonly Stopwatch clock = new Stopwatch();
        readonly UTF8Encoding utf8 = new UTF8Encoding(false);
        string directory, token;
        string[] settings;
        int timeout;
        float oldStep;
        long rows, steps;
        bool running;
        ChaControl actor;

        string Local(string name) { return Path.Combine(directory, name); }
        StreamWriter NewText(string name)
        {
            return new StreamWriter(new FileStream(Local(name), FileMode.CreateNew, FileAccess.Write, FileShare.Read), utf8);
        }

        static string HashFile(string path)
        {
            using (var hash = SHA256.Create())
            using (var file = File.OpenRead(path)) return Job.Hex(hash.ComputeHash(file));
        }

        void Awake()
        {
            // 普通游戏启动不触发，三项同时匹配才接管这次专用进程。
            if (!Application.isBatchMode) return;
            var args = Environment.GetCommandLineArgs();
            int i = Array.IndexOf(args, "-kksMotionLab");
            if (i < 0 || i + 2 >= args.Length) return;
            directory = Path.GetFullPath(args[i+1]);
            token = args[i+2];
            if (token.Length != 32 || !File.Exists(Local("driver.txt"))) return;
            settings = File.ReadAllLines(Local("driver.txt"), utf8);
            if (settings.Length != 18 || settings[0] != token ||
                !string.Equals(Path.GetFullPath(Paths.GameRootPath).TrimEnd('\\', '/'),
                               settings[1].TrimEnd('\\', '/'), StringComparison.OrdinalIgnoreCase)) return;
            using (var log = NewText("started.txt")) log.WriteLine(token);
            oldStep = Time.captureDeltaTime;
            timeout = Job.Int(settings[6]);
            clock.Start();
            running = true;
            Application.runInBackground = true;
            QualitySettings.vSyncCount = 0;
            Application.targetFrameRate = -1;
            StartCoroutine(Drive(Exercise()));
        }

        void CheckStop()
        {
            if (clock.Elapsed.TotalSeconds >= timeout || File.Exists(Local("stop")))
                throw new OperationCanceledException("Replay stopped by request or time limit");
        }

        void Finish(Exception error)
        {
            if (!running) return;
            running = false;
            try
            {
                Time.captureDeltaTime = oldStep;
                if (actor) Manager.Character.DeleteChara(actor);
                if (error != null)
                {
                    using (var log = NewText("failure.txt")) log.WriteLine(error.ToString());
                    return;
                }
                CheckStop();
                using (var log = NewText("receipt.txt"))
                {
                    log.WriteLine(token);
                    log.WriteLine(rows.ToString(Job.Inv));
                    log.WriteLine(steps.ToString(Job.Inv));
                    log.WriteLine(HashFile(Local("frames.csv")));
                }
            }
            catch (Exception e)
            {
                using (var log = NewText("failure.txt")) log.WriteLine(e.ToString());
            }
            finally
            {
                try { ExitDialog.GameEnd(false); }
                catch { Application.Quit(); }
            }
        }

        void Update()
        {
            if (!running || (clock.Elapsed.TotalSeconds < timeout && !File.Exists(Local("stop")))) return;
            Finish(new OperationCanceledException("Replay stopped by request or time limit"));
        }

        IEnumerator Drive(IEnumerator task)
        {
            Exception error = null;
            while (running)
            {
                object next;
                try
                {
                    if (!task.MoveNext()) break;
                    next = task.Current;
                }
                catch (Exception e) { error = e; break; }
                yield return next;
            }
            try { ((IDisposable)task).Dispose(); }
            catch (Exception e) { error = e; }
            Finish(error);
        }

        IEnumerator Exercise()
        {
            string[] files = { Local("plan.json"), Local("jobs.tsv"), Local("bones.tsv"), settings[3] };
            for (int i = 0; i < files.Length; ++i)
                Job.Check(HashFile(files[i]) == settings[14+i], "Preflight file changed: " + Path.GetFileName(files[i]));
            int waited = 0;
            while (waited < 45 || Manager.Character.dictEntryChara == null ||
                   (Time.realtimeSinceStartup < 6f && waited < 300))
            {
                CheckStop();
                yield return null;
                waited++;
            }
            var file = new ChaFileControl();
            Job.Check(file.LoadCharaFile(settings[3], 1), "Cannot load selected female card");
            var anchor = new GameObject("KKS Motion Lab");
            DontDestroyOnLoad(anchor);
            actor = Manager.Character.CreateChara(1, 0, anchor, 0, file, true);
            Job.Check(actor && actor.Load(), "KKS failed to create the character");
            actor.visibleAll = true;
            for (int i = 0; i < 150; ++i) yield return null;

            var selected = new HashSet<int>();
            if (settings[5].Length > 0)
                foreach (string value in settings[5].Split(',')) selected.Add(Job.Int(value));
            var end = new WaitForEndOfFrame();
            using (var frames = NewText("frames.csv"))
            using (var renderers = NewText("renderers.tsv"))
            using (var bones = NewText("rig.tsv"))
            using (var progress = NewText("progress.tsv"))
            {
                frames.WriteLine(Header);
                renderers.WriteLine("outfit\tactive\tbody\tvertices\tpath");
                bones.WriteLine("outfit\tindex\tparent\tname\tmapped");
                progress.WriteLine("outfit\tordinal\trowsBefore\tstepsBefore");
                foreach (string value in settings[4].Split(','))
                {
                    int outfit = Job.Int(value);
                    if ((int)actor.fileStatus.coordinateType != outfit)
                    {
                        Job.Check(actor.ChangeCoordinateTypeAndReload((ChaFileDefine.CoordinateType)outfit),
                                  "Outfit reload failed");
                        for (int i = 0; i < 100; ++i) yield return null;
                    }
                    Job.Check((int)actor.fileStatus.coordinateType == outfit && actor.objTop && actor.animBody,
                              "Requested outfit or body unavailable");
                    var anim = actor.animBody;
                    var rig = new Rig(anim.transform, Local("bones.tsv"), outfit, bones);
                    using (var surfaces = new Surfaces(actor, outfit, settings[7], settings[8], renderers))
                    using (var player = new Controller(actor, settings))
                    using (var input = new ShardReader(settings[2]))
                    {
                        if (settings[9].Length != 0)
                            for (int i = 0; i < 6; ++i) yield return null;
                        foreach (var job in Job.Read(Local("jobs.tsv")))
                        {
                            CheckStop();
                            progress.WriteLine(string.Format(Job.Inv, "{0}\t{1}\t{2}\t{3}", outfit, job.Ordinal, rows, steps));
                            progress.Flush();
                            var clip = new Clip(job, input.Read(job), rig.Map);
                            rig.Restore();
                            Time.captureDeltaTime = (float)(1.0 / job.Rate);
                            for (int f = 0; f < job.Frames; ++f)
                            {
                                yield return null;
                                clip.Sample(f);
                                player.Apply(rig, clip, f, job.Frames);
                                yield return end;
                                int ik = player.Confirm();
                                Job.Check(actor && actor.animBody == anim && (int)actor.fileStatus.coordinateType == outfit,
                                          "Character or outfit changed during playback");
                                steps++;
                                if (selected.Count > 0 && !selected.Contains(f)) continue;
                                int missing = rig.Missing(clip);
                                surfaces.Measure();
                                frames.WriteLine(string.Format(Job.Inv,
                                    "{0},{1},{2},{3},{4},{5},{6},{7},{8},{9},{10:G9},{11},{12},{13}",
                                    outfit, job.Ordinal, f, clip.Channels.Count - missing, missing,
                                    clip.Ignored, surfaces.Active, surfaces.Changed, surfaces.BodyVertices,
                                    surfaces.BodyVisible, rig.Delta(clip), surfaces.Hits, surfaces.Flat, ik));
                                if (++rows % 128 == 0) frames.Flush();
                            }
                        }
                        rig.Restore();
                    }
                    frames.Flush();
                    yield return null;
                }
            }
            Job.Check(rows > 0 && steps >= rows, "No replay samples");
        }
    }
}
