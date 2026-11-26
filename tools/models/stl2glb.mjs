// Offline pipeline: binary STL -> weld -> simplify to a triangle budget -> quantize -> meshopt -> GLB.
// usage: node stl2glb.mjs in.stl out.glb [targetRatio=0.1] [name] [colourHex]
// Colours are the conventional anatomy-atlas colour of the tissue (the BodyParts3D data has none): schematic, not a photograph.
import fs from 'node:fs';
import { Document, NodeIO } from '@gltf-transform/core';
import { EXTMeshoptCompression, KHRMeshQuantization } from '@gltf-transform/extensions';
import { weld, simplify, quantize, dedup, prune } from '@gltf-transform/functions';
import { MeshoptEncoder, MeshoptSimplifier, MeshoptDecoder } from 'meshoptimizer';

const [inp, out, ratioS, name = 'model', hex = 'D9CFC0'] = process.argv.slice(2);
const rgb = [0, 2, 4].map(i => Math.pow(parseInt(hex.slice(i, i + 2), 16) / 255, 2.2)); // sRGB hex -> linear glTF colour
const ratio = parseFloat(ratioS ?? '0.1');
await MeshoptEncoder.ready; await MeshoptSimplifier.ready; await MeshoptDecoder.ready;
const b = fs.readFileSync(inp);
const n = b.readUInt32LE(80);
if (84 + n * 50 !== b.length) throw new Error('not a binary STL');
const pos = new Float32Array(n * 9);
for (let i = 0; i < n; i++) for (let k = 0; k < 9; k++) pos[i * 9 + k] = b.readFloatLE(84 + i * 50 + 12 + k * 4);
// center on the origin and scale to a unit box so every sticker frames the same way (real size kept in extras.sizeMM)
let mn=[1e30,1e30,1e30], mx=[-1e30,-1e30,-1e30];
for (let i=0;i<pos.length;i+=3) for (let k=0;k<3;k++){ mn[k]=Math.min(mn[k],pos[i+k]); mx[k]=Math.max(mx[k],pos[i+k]); }
const ctr=mn.map((v,k)=>(v+mx[k])/2), span=Math.max(mx[0]-mn[0],mx[1]-mn[1],mx[2]-mn[2]);
for (let i=0;i<pos.length;i+=3) for (let k=0;k<3;k++) pos[i+k]=(pos[i+k]-ctr[k])/span;
const doc = new Document(); const buf = doc.createBuffer();
const P = doc.createAccessor().setType('VEC3').setArray(pos).setBuffer(buf);
const prim = doc.createPrimitive().setAttribute('POSITION', P).setMaterial(doc.createMaterial(name).setBaseColorFactor([...rgb, 1]).setRoughnessFactor(0.6).setMetallicFactor(0));
const mesh = doc.createMesh(name).setExtras({ sizeMM: Math.round(span), colour: 'atlas convention, not from the source data' }).addPrimitive(prim);
doc.getRoot().listScenes()[0] ?? doc.createScene('s').addChild(doc.createNode(name).setMesh(mesh));
if (!doc.getRoot().listScenes().length) { /* created above */ }
await doc.transform(weld({ tolerance: 0.0001 }), simplify({ simplifier: MeshoptSimplifier, ratio, error: 0.01 }), dedup(), prune());
doc.createExtension(EXTMeshoptCompression).setRequired(true).setEncoderOptions({ method: EXTMeshoptCompression.EncoderMethod.FILTER });
const io = new NodeIO().registerExtensions([EXTMeshoptCompression, KHRMeshQuantization]).registerDependencies({ 'meshopt.encoder': MeshoptEncoder, 'meshopt.decoder': MeshoptDecoder });
await io.write(out, doc);
const tris = doc.getRoot().listMeshes()[0].listPrimitives()[0].getIndices()?.getCount() / 3;
console.log(JSON.stringify({ name, inKB: Math.round(b.length / 1024), outKB: Math.round(fs.statSync(out).size / 1024), triIn: n, triOut: tris }));
