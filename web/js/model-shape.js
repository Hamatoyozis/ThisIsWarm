/* Reads the files of a 3D model, web/models/<name>/, and gives them to the graphics card.

   board.bin: the length of a JSON text, the text, the vertices (16 bytes each) and the triangles.
   The text says where every sensor stands and which number every part has: see model/kit.py. */

const VERTEX = 16; // bytes
const PART_BYTE = 6; // the byte of a vertex that has the number of its part

async function readFile(name, file) {
  const response = await fetch(`models/${name}/${file}`);
  if (!response.ok) throw new Error(`${file}: ${response.status}`);
  return response;
}

const readPicture = async (name, file) =>
  createImageBitmap(await (await readFile(name, file)).blob());

export async function loadShape(gl, name) {
  const [file, ...pictures] = await Promise.all([
    readFile(name, 'board.bin').then((response) => response.arrayBuffer()),
    readPicture(name, 'board-pcb.jpg'),
    readPicture(name, 'board-parts.jpg'),
  ]);
  const length = new DataView(file).getUint32(0, true);
  const info = JSON.parse(new TextDecoder().decode(new Uint8Array(file, 4, length)));
  const vertices = new Uint8Array(file, 4 + length, info.vertices * VERTEX);
  const afterVertices = 4 + length + vertices.length;
  const triangles = new Uint32Array(file.slice(afterVertices, afterVertices + info.indices * 4));
  const { sorted, ranges } = sortByPart(vertices, triangles);
  const mesh = uploadMesh(gl, vertices, sorted);
  pictures.forEach((picture, unit) => uploadPicture(gl, unit, picture, unit === 0));

  return {
    info,
    /** Draws only some of the parts. wanted gets the number of a part. */
    draw(wanted) {
      gl.bindVertexArray(mesh);
      for (const { part, first, count } of ranges) {
        if (wanted(part)) gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_INT, first * 4);
      }
    },
  };
}

/** Puts the triangles of a part together, so that a part is one range and can be left out. */
function sortByPart(vertices, triangles) {
  const partOf = (i) => vertices[triangles[i] * VERTEX + PART_BYTE];
  const byPart = new Map();
  for (let i = 0; i < triangles.length; i += 3) {
    const part = partOf(i);
    if (!byPart.has(part)) byPart.set(part, []);
    byPart.get(part).push(triangles[i], triangles[i + 1], triangles[i + 2]);
  }
  const sorted = new Uint32Array(triangles.length);
  const ranges = [];
  let first = 0;
  for (const [part, indices] of [...byPart].sort(([a], [b]) => a - b)) {
    sorted.set(indices, first);
    ranges.push({ part, first, count: indices.length });
    first += indices.length;
  }
  return { sorted, ranges };
}

function uploadMesh(gl, vertices, triangles) {
  const mesh = gl.createVertexArray();
  gl.bindVertexArray(mesh);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, vertices, gl.STATIC_DRAW);
  gl.vertexAttribPointer(0, 3, gl.SHORT, false, VERTEX, 0); // position
  gl.vertexAttribIPointer(1, 2, gl.UNSIGNED_BYTE, VERTEX, PART_BYTE); // part, picture
  gl.vertexAttribPointer(2, 3, gl.BYTE, true, VERTEX, 8); // normal
  gl.vertexAttribPointer(3, 1, gl.UNSIGNED_BYTE, true, VERTEX, 11); // gloss
  gl.vertexAttribPointer(4, 2, gl.UNSIGNED_SHORT, true, VERTEX, 12); // place in the picture
  for (let i = 0; i < 5; i++) gl.enableVertexAttribArray(i);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, triangles, gl.STATIC_DRAW);
  return mesh;
}

function uploadPicture(gl, unit, picture, withMipmaps) {
  const texture = gl.TEXTURE_2D;
  gl.activeTexture(gl.TEXTURE0 + unit);
  gl.bindTexture(texture, gl.createTexture());
  gl.texImage2D(texture, 0, gl.RGB8, gl.RGB, gl.UNSIGNED_BYTE, picture);
  if (withMipmaps) gl.generateMipmap(texture);
  const small = withMipmaps ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR;
  gl.texParameteri(texture, gl.TEXTURE_MIN_FILTER, small);
  gl.texParameteri(texture, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(texture, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  const sharp = gl.getExtension('EXT_texture_filter_anisotropic');
  if (sharp) gl.texParameterf(texture, sharp.TEXTURE_MAX_ANISOTROPY_EXT, 8);
  picture.close();
}
