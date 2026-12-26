// Turns drawings into lists of dot positions.

const SIZE = 420;

// Draw something on a hidden canvas, then put the dots where there is ink.
function dotsFrom(draw, count, height) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = SIZE;
  const pen = canvas.getContext("2d", { willReadFrequently: true });
  pen.textAlign = "center";
  pen.lineCap = pen.lineJoin = "round";
  draw(pen);
  const pixels = pen.getImageData(0, 0, SIZE, SIZE).data;
  const ink = [];
  for (let i = 0; i < SIZE * SIZE; i++) if (pixels[i * 4 + 3] > 120) ink.push(i);
  const dots = new Float32Array(count * 3);
  for (let i = 0; i < count && ink.length; i++) {
    const spot = ink[Math.floor(Math.random() * ink.length)];
    dots[i * 3] = ((spot % SIZE) + Math.random() - SIZE / 2) / SIZE * height;
    dots[i * 3 + 1] = (SIZE / 2 - Math.floor(spot / SIZE) - Math.random()) / SIZE * height;
    dots[i * 3 + 2] = (Math.random() - 0.5) * 0.45;
  }
  return dots;
}

export function letterDots(letter, count) {
  return dotsFrom((pen) => {
    let size = 300;
    const setFont = () => { pen.font = `600 ${size}px Geist, "Nirmala UI", "Noto Sans", sans-serif`; return pen.measureText(letter); };
    let box = setFont();
    size *= Math.min(330 / box.width, 330 / (box.actualBoundingBoxAscent + box.actualBoundingBoxDescent));
    box = setFont();
    pen.fillText(letter, SIZE / 2, SIZE / 2 + (box.actualBoundingBoxAscent - box.actualBoundingBoxDescent) / 2);
  }, count, 5.4);
}

export function pageDots(count) {
  return dotsFrom((pen) => {
    pen.lineWidth = 7;
    pen.beginPath();
    pen.roundRect(85, 30, 250, 360, 22);
    pen.stroke();
    pen.fillRect(120, 78, 120, 20);
    [180, 160, 175, 110, 180, 140].forEach((width, i) => pen.fillRect(120, 132 + i * 38, width, 9));
  }, count, 5.2);
}

export function tickDots(count) {
  return dotsFrom((pen) => {
    pen.lineWidth = 20;
    pen.beginPath();
    pen.arc(210, 210, 165, 0, 7);
    pen.stroke();
    pen.lineWidth = 38;
    pen.beginPath();
    pen.moveTo(138, 216);
    pen.lineTo(190, 268);
    pen.lineTo(286, 158);
    pen.stroke();
  }, count, 5);
}

// A wide field of dots, for the wave behind the headline.
export function waveDots(count) {
  const dots = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    dots[i * 3] = (Math.random() - 0.5) * 20;
    dots[i * 3 + 1] = -1.75;
    dots[i * 3 + 2] = 2.5 - Math.random() * 8;
  }
  return dots;
}
