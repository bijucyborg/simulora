import { Canvas, useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { BoxGeometry, EdgesGeometry, Vector3 } from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

export interface SceneBox { key: string; x: number; y: number; z: number; l: number; w: number; h: number; colour: string }
interface Size { l: number; w: number; h: number }
const FOV = 40;
const M = 0.001; // the plan is in millimetres

function Controls({ room }: { room: Size }) {
  const { camera, gl, invalidate, size } = useThree();
  useEffect(() => {
    const controls = new OrbitControls(camera, gl.domElement);
    // As near as possible with every corner of the room in view, whatever the shape of the window.
    const back = new Vector3(0.42, 0.5, 0.76).normalize();
    const right = new Vector3(0, 1, 0).cross(back).normalize();
    const up = back.clone().cross(right);
    const tall = Math.tan((FOV / 2) * (Math.PI / 180)) * 0.92; // leaves a margin
    const wide = tall * (size.width / size.height);
    let distance = 0;
    for (const x of [-1, 1]) for (const y of [-1, 1]) for (const z of [-1, 1]) {
      const corner = new Vector3((x * room.l) / 2, (y * room.h) / 2, (z * room.w) / 2).multiplyScalar(M);
      distance = Math.max(distance, corner.dot(back) + Math.max(Math.abs(corner.dot(right)) / wide, Math.abs(corner.dot(up)) / tall));
    }
    camera.position.copy(back.multiplyScalar(distance));
    controls.target.set(0, 0, 0);
    controls.maxPolarAngle = Math.PI / 2;
    controls.addEventListener("change", () => invalidate());
    controls.update();
    invalidate();
    return () => controls.dispose();
  }, [camera, gl, invalidate, room.l, room.w, room.h, size.width, size.height]);
  return null;
}

function Block({ box, room, onPick }: { box: SceneBox; room: Size; onPick?: (key: string) => void }) {
  const gap = 12; // so that neighbours can be told apart
  const [l, w, h] = [(box.l - gap) * M, (box.w - gap) * M, (box.h - gap) * M];
  const edges = useMemo(() => new EdgesGeometry(new BoxGeometry(l, h, w)), [l, w, h]);
  useEffect(() => () => edges.dispose(), [edges]);
  return (
    <group position={[(box.x + box.l / 2 - room.l / 2) * M, (box.z + box.h / 2 - room.h / 2) * M, (box.y + box.w / 2 - room.w / 2) * M]}>
      <mesh onClick={onPick && ((e) => { if (e.delta < 4) { e.stopPropagation(); onPick(box.key); } })}
        onPointerOver={onPick && (() => { document.body.style.cursor = "pointer"; })}
        onPointerOut={onPick && (() => { document.body.style.cursor = ""; })}>
        <boxGeometry args={[l, h, w]} />
        <meshLambertMaterial color={box.colour} />
      </mesh>
      <lineSegments geometry={edges}><lineBasicMaterial color="#1b1b1b" /></lineSegments>
    </group>
  );
}

export default function Scene({ boxes, room, deck, onPick }: {
  boxes: SceneBox[]; room: Size; deck: number; onPick?: (key: string) => void;
}) {
  const frame = useMemo(() => new EdgesGeometry(new BoxGeometry(room.l * M, room.h * M, room.w * M)), [room.l, room.w, room.h]);
  useEffect(() => () => { frame.dispose(); document.body.style.cursor = ""; }, [frame]);
  return (
    <Canvas frameloop="demand" camera={{ fov: FOV }} aria-label="3D view. The list beside it has the same information." role="img">
      <ambientLight intensity={1.6} />
      <directionalLight position={[4, 9, 6]} intensity={1.9} />
      <Controls room={room} />
      {!deck && <lineSegments geometry={frame}><lineBasicMaterial color="#777" /></lineSegments>}
      <mesh position={[0, (-room.h / 2 - 15) * M, 0]}><boxGeometry args={[room.l * M, 30 * M, room.w * M]} /><meshLambertMaterial color="#d6d6d6" /></mesh>
      {deck > 0 && <mesh position={[0, (-room.h / 2 + deck / 2) * M, 0]}><boxGeometry args={[room.l * M, deck * M, room.w * M]} /><meshLambertMaterial color="#b58d5c" /></mesh>}
      {boxes.map((b) => <Block key={b.key} box={b} room={room} onPick={onPick} />)}
    </Canvas>
  );
}
