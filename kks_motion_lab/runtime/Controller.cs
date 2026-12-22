using System;
using UnityEngine;

namespace KksMotionLab
{
    // 只在指定了与动作匹配的控制器和状态时，使用本体的 Animator 路线。
    internal sealed class Controller : IDisposable
    {
        readonly Animator anim;
        readonly RuntimeAnimatorController original;
        readonly AnimatorCullingMode culling;
        readonly float speed;
        readonly bool enabled;
        readonly string state, clip;
        readonly MotionIK ik;
        float target;

        internal Controller(ChaControl actor, string[] config)
        {
            anim = actor.animBody;
            enabled = anim.enabled;
            original = anim.runtimeAnimatorController;
            culling = anim.cullingMode;
            speed = anim.speed;
            if (config[9].Length == 0)
            {
                anim.enabled = false;
                return;
            }

            state = config[11];
            clip = config[12];
            var controller = CommonLib.LoadAsset<RuntimeAnimatorController>(config[9], config[10]);
            Job.Check(controller, "Controller was not loaded by KKS");
            anim.cullingMode = AnimatorCullingMode.AlwaysAnimate;
            anim.runtimeAnimatorController = controller;
            anim.speed = 0;
            anim.enabled = true;
            if (config[13] == "1")
            {
                var data = GlobalMethod.LoadAllFolderInOneFile<TextAsset>("h/list/", config[10]);
                Job.Check(data, "No MotionIK data for this controller");
                ik = new MotionIK(actor);
                ik.Reset();
                Job.Check(ik.LoadData(data), "MotionIK rejected its data");
            }
        }

        internal void Apply(Rig rig, Clip curves, int frame, int count)
        {
            if (state == null)
            {
                Job.Check(!anim.enabled, "Animator re-enabled during local replay");
                rig.Apply(curves);
                return;
            }
            target = Mathf.Min(0.999999f, (float)frame / Math.Max(1, count - 1));
            anim.Play(state, 0, target);
            if (ik != null) ik.Calc(state);
        }

        internal int Confirm()
        {
            if (state == null)
            {
                Job.Check(!anim.enabled, "Animator overrode local playback");
                return -1;
            }
            var current = anim.GetCurrentAnimatorStateInfo(0);
            Job.Check(anim.enabled && current.shortNameHash == Animator.StringToHash(state) &&
                      Math.Abs(current.normalizedTime - target) < 0.0015f, "Animator state or time differs");
            var playing = anim.GetCurrentAnimatorClipInfo(0);
            Job.Check(playing.Length == 1 && playing[0].clip && playing[0].clip.name == clip &&
                      playing[0].weight > 0.999f && !anim.IsInTransition(0), "Unexpected or blended clip");
            return ik == null ? -1 : ik.enabled ? 1 : 0;
        }

        public void Dispose()
        {
            if (ik != null) ik.Release();
            if (!anim) return;
            if (state != null)
            {
                anim.runtimeAnimatorController = original;
                anim.cullingMode = culling;
                anim.speed = speed;
            }
            anim.enabled = enabled;
        }
    }
}
