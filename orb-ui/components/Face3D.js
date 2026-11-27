'use client';

// Face3D — stylized JARVIS-style 3D face for the Ramalah orb UI.
// HONEST NOTE: this is a hologram-STYLE face rendered on a normal screen
// (transparent additive materials + scanlines + glow). It is NOT a real
// projected hologram — no hardware here projects light into the air.
// Presentational only: no API calls, no microphone, no camera.
// Props: { amplitude (0..1, mouth/jaw drive), lookAt {x,y} in -1..1,
//         present (bool — head turns to face the user / returns to center),
//         speaking (bool — brightens the mouth glow) }.

import { useEffect, useRef } from 'react';
import * as THREE from 'three';

const CYAN = 0x00d4ff;
const ORANGE = 0xff9a3c;

export default function Face3D({ amplitude = 0, lookAt = { x: 0, y: 0 }, present = false, speaking = false }) {
  const mountRef = useRef(null);
  // Latest props, read inside the animation loop without re-creating it.
  const propsRef = useRef({ amplitude, lookAt, present, speaking });
  propsRef.current = { amplitude, lookAt, present, speaking };

  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return undefined;
    let cancelled = false;

    // --- Renderer / scene / camera ---
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setClearColor(0x000000, 0);
    mount.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
    camera.position.set(0, 0.15, 5.2);

    const disposables = [];
    const track = (obj) => {
      disposables.push(obj);
      return obj;
    };

    // Lights (low cost: one ambient + one directional + one point).
    scene.add(new THREE.AmbientLight(0x88ccff, 0.7));
    const key = new THREE.DirectionalLight(0xffffff, 1.1);
    key.position.set(2, 3, 4);
    scene.add(key);
    const rim = new THREE.PointLight(CYAN, 12, 12);
    rim.position.set(0, 0.5, -2.5);
    scene.add(rim);

    const head = new THREE.Group();
    scene.add(head);

    // --- Skull: dark metallic solid core + cyan wireframe shell (hybrid) ---
    const coreGeo = track(new THREE.IcosahedronGeometry(1.05, 1)); // low-poly: 80 faces
    const coreMat = track(
      new THREE.MeshStandardMaterial({
        color: 0x0b1622,
        metalness: 0.9,
        roughness: 0.35,
        transparent: true,
        opacity: 0.92,
      }),
    );
    const core = new THREE.Mesh(coreGeo, coreMat);
    core.scale.set(0.92, 1.08, 0.95);
    head.add(core);

    const wireGeo = track(new THREE.IcosahedronGeometry(1.12, 1));
    const wireMat = track(
      new THREE.MeshBasicMaterial({
        color: CYAN,
        wireframe: true,
        transparent: true,
        opacity: 0.55,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      }),
    );
    const wire = new THREE.Mesh(wireGeo, wireMat);
    wire.scale.copy(core.scale);
    head.add(wire);

    // --- Eyes: glowing cyan spheres (blink via scaleY) + orange brow accents ---
    const eyeGeo = track(new THREE.SphereGeometry(0.13, 16, 12));
    const eyeMat = track(
      new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, opacity: 0.95, blending: THREE.AdditiveBlending, depthWrite: false }),
    );
    const eyeL = new THREE.Mesh(eyeGeo, eyeMat);
    eyeL.position.set(-0.38, 0.22, 0.92);
    const eyeR = new THREE.Mesh(eyeGeo, eyeMat);
    eyeR.position.set(0.38, 0.22, 0.92);
    head.add(eyeL, eyeR);

    const browGeo = track(new THREE.BoxGeometry(0.34, 0.035, 0.05));
    const browMat = track(
      new THREE.MeshBasicMaterial({ color: ORANGE, transparent: true, opacity: 0.9, blending: THREE.AdditiveBlending, depthWrite: false }),
    );
    const browL = new THREE.Mesh(browGeo, browMat);
    browL.position.set(-0.38, 0.44, 0.9);
    browL.rotation.z = 0.12;
    const browR = new THREE.Mesh(browGeo, browMat);
    browR.position.set(0.38, 0.44, 0.9);
    browR.rotation.z = -0.12;
    head.add(browL, browR);

    // --- Nose ridge: thin dark-metallic wedge ---
    const noseGeo = track(new THREE.ConeGeometry(0.07, 0.42, 4));
    const noseMat = track(new THREE.MeshStandardMaterial({ color: 0x14273a, metalness: 0.9, roughness: 0.4 }));
    const nose = new THREE.Mesh(noseGeo, noseMat);
    nose.position.set(0, -0.08, 0.98);
    nose.rotation.x = Math.PI;
    nose.rotation.y = Math.PI / 4;
    head.add(nose);

    // --- Jaw + mouth: jaw drops and mouth glow brightens with amplitude ---
    const jawGeo = track(new THREE.BoxGeometry(0.62, 0.16, 0.3));
    const jawMat = track(new THREE.MeshStandardMaterial({ color: 0x0e1c2c, metalness: 0.85, roughness: 0.4 }));
    const jaw = new THREE.Mesh(jawGeo, jawMat);
    jaw.position.set(0, -0.62, 0.62);
    head.add(jaw);

    const mouthGeo = track(new THREE.PlaneGeometry(0.5, 0.07));
    const mouthMat = track(
      new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, opacity: 0.25, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }),
    );
    const mouth = new THREE.Mesh(mouthGeo, mouthMat);
    mouth.position.set(0, -0.5, 0.98);
    head.add(mouth);

    // --- Arc-reactor ring behind the head: torus + emissive core disc ---
    const ringGeo = track(new THREE.TorusGeometry(1.75, 0.045, 12, 64));
    const ringMat = track(
      new THREE.MeshBasicMaterial({ color: ORANGE, transparent: true, opacity: 0.85, blending: THREE.AdditiveBlending, depthWrite: false }),
    );
    const ring = new THREE.Mesh(ringGeo, ringMat);
    ring.position.z = -0.9;
    scene.add(ring);
    const ring2Geo = track(new THREE.TorusGeometry(1.95, 0.015, 8, 64));
    const ring2Mat = track(
      new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, opacity: 0.5, blending: THREE.AdditiveBlending, depthWrite: false }),
    );
    const ring2 = new THREE.Mesh(ring2Geo, ring2Mat);
    ring2.position.z = -0.95;
    scene.add(ring2);

    // --- Floating particles (hologram dust) ---
    const pCount = 140;
    const pGeo = track(new THREE.BufferGeometry());
    const pPos = new Float32Array(pCount * 3);
    for (let i = 0; i < pCount; i++) {
      const r = 1.6 + Math.random() * 1.8;
      const th = Math.random() * Math.PI * 2;
      const ph = Math.acos(2 * Math.random() - 1);
      pPos[i * 3] = r * Math.sin(ph) * Math.cos(th);
      pPos[i * 3 + 1] = r * Math.cos(ph) * 0.9;
      pPos[i * 3 + 2] = r * Math.sin(ph) * Math.sin(th) - 0.4;
    }
    pGeo.setAttribute('position', new THREE.BufferAttribute(pPos, 3));
    const pMat = track(
      new THREE.PointsMaterial({ color: CYAN, size: 0.035, transparent: true, opacity: 0.7, blending: THREE.AdditiveBlending, depthWrite: false }),
    );
    const particles = new THREE.Points(pGeo, pMat);
    scene.add(particles);

    // --- Resize ---
    const resize = () => {
      if (cancelled) return;
      const w = mount.clientWidth || 320;
      const h = mount.clientHeight || 320;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    resize();
    window.addEventListener('resize', resize);

    // --- Animation loop ---
    let raf = 0;
    const clock = new THREE.Clock();
    let nextBlinkAt = 2.5 + Math.random() * 2; // seconds; blink every ~3–5s
    let blinkT = -1; // -1 = not blinking, else 0..1 progress of the blink
    const smooth = { rotY: 0, rotX: 0, jawY: 0, mouth: 0.25 };

    const animate = () => {
      if (cancelled) return;
      raf = requestAnimationFrame(animate);
      const t = clock.getElapsedTime();
      const { amplitude: amp, lookAt: look, present: isPresent, speaking: isSpeaking } = propsRef.current;
      const a = Math.max(0, Math.min(1, amp || 0));

      // Blink: quick lid scale (eyes squash to a slit and back in ~180ms).
      if (blinkT < 0 && t >= nextBlinkAt) blinkT = 0;
      if (blinkT >= 0) {
        blinkT += 1 / 60 / 0.18;
        if (blinkT >= 1) {
          blinkT = -1;
          nextBlinkAt = t + 3 + Math.random() * 2;
        }
      }
      const lid = blinkT >= 0 ? Math.max(0.08, 1 - Math.sin(blinkT * Math.PI) * 0.92) : 1;
      eyeL.scale.y = lid;
      eyeR.scale.y = lid;

      // Head: lerp toward the user's face position; drift back to center
      // when nobody is present. Plus a subtle idle bob/breathe.
      const targetY = isPresent ? Math.max(-1, Math.min(1, look.x || 0)) * 0.55 : 0;
      const targetX = isPresent ? -Math.max(-1, Math.min(1, look.y || 0)) * 0.35 : 0;
      smooth.rotY += (targetY - smooth.rotY) * 0.06;
      smooth.rotX += (targetX - smooth.rotX) * 0.06;
      head.rotation.y = smooth.rotY + Math.sin(t * 0.5) * 0.03;
      head.rotation.x = smooth.rotX + Math.sin(t * 0.7) * 0.02;
      head.position.y = Math.sin(t * 1.1) * 0.04;
      wire.rotation.y = t * 0.08; // slow wireframe drift

      // Mouth/jaw: jaw drops with amplitude, mouth glow scales + brightens.
      // A little extra wobble while speaking so a flat amplitude still moves.
      const mouthAmp = isSpeaking ? a + Math.sin(t * 22) * 0.06 * a : a;
      smooth.jawY += (-0.1 * mouthAmp - smooth.jawY) * 0.25;
      jaw.position.y = -0.62 + smooth.jawY;
      const targetMouth = 0.25 + mouthAmp * 0.75 + (isSpeaking ? 0.15 : 0);
      smooth.mouth += (targetMouth - smooth.mouth) * 0.2;
      mouth.scale.set(1 + mouthAmp * 0.5, 1 + mouthAmp * 2.2, 1);
      mouthMat.opacity = Math.max(0.15, Math.min(1, smooth.mouth));
      eyeMat.opacity = isSpeaking ? 1 : 0.9;

      // Hologram shimmer: slow opacity pulse on the wireframe + rings.
      const shimmer = 0.45 + Math.sin(t * 1.8) * 0.15;
      wireMat.opacity = shimmer;
      ringMat.opacity = 0.7 + Math.sin(t * 2.4) * 0.15;
      ring.rotation.z = t * 0.15;
      ring2.rotation.z = -t * 0.1;
      particles.rotation.y = t * 0.05;
      particles.position.y = Math.sin(t * 0.6) * 0.08;

      renderer.render(scene, camera);
    };
    animate();

    // --- Full cleanup (StrictMode double-mount safe) ---
    return () => {
      cancelled = true;
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', resize);
      scene.traverse((obj) => {
        if (obj.geometry) obj.geometry.dispose();
        const mats = Array.isArray(obj.material) ? obj.material : obj.material ? [obj.material] : [];
        mats.forEach((m) => m.dispose());
      });
      disposables.forEach((d) => {
        try {
          d.dispose();
        } catch {}
      });
      renderer.dispose();
      if (renderer.domElement && renderer.domElement.parentNode === mount) {
        mount.removeChild(renderer.domElement);
      }
    };
  }, []);

  return (
    <div className="face3d-wrap" ref={mountRef} aria-label="Ramalah 3D face" role="img">
      <div className="face3d-scanlines" aria-hidden="true" />
    </div>
  );
}
