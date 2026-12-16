# One request at a time on one worker thread: the GPU is shared with ACE, and a queue of two
# 4-bit generations is still faster than two at once. Jobs are kept in memory; the node is
# gone within the hour anyway, and the app stores what it wants.
import os, queue, subprocess, tempfile, threading, time, uuid, json
import torch
from fastapi import FastAPI, File, Form, UploadFile, HTTPException
from transformers import AutoProcessor, BitsAndBytesConfig, MusicFlamingoForConditionalGeneration
MODEL = os.environ.get("MF_MODEL", "nvidia/music-flamingo-2601-hf")
DEFAULT = ("Describe this track in full detail - tell me the genre, tempo, and key, then dive into the "
           "instruments, production style, and overall mood it creates.")
state = {"status": "loading", "error": None, "loaded_in": None}
jobs, work = {}, queue.Queue()
model = processor = None
def load():
    global model, processor
    t = time.time()
    try:
        processor = AutoProcessor.from_pretrained(MODEL)
        # Full precision on a 48 GB card. On a 24 GB one ACE keeps ~16 GB once it has run a
        # take (its allocator holds on to the activations), so 4-bit there, and even that
        # ran out of memory beside a running cover: the 24 GB card is for ACE alone.
        big = torch.cuda.get_device_properties(0).total_memory / 2**30 >= 40
        quant = None if big else BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
                                                    llm_int8_skip_modules=["audio_tower", "multi_modal_projector", "lm_head"])
        model = MusicFlamingoForConditionalGeneration.from_pretrained(MODEL, quantization_config=quant, torch_dtype=torch.bfloat16, device_map="cuda:0")
        state.update(status="ok", loaded_in=round(time.time() - t), precision="bf16" if big else "nf4")
    except Exception as e:
        state.update(status="failed", error=repr(e)[:800])
def run(job):
    wav = job["path"] + ".wav"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", job["path"], "-ac", "1", "-ar", "16000", wav], check=True, timeout=120)
    conversation = [{"role": "user", "content": [{"type": "text", "text": job["prompt"]}, {"type": "audio", "path": wav}]}]
    inputs = processor.apply_chat_template(conversation, tokenize=True, add_generation_prompt=True, return_dict=True).to(model.device)
    inputs["input_features"] = inputs["input_features"].to(model.dtype)
    with torch.inference_mode():
        out = model.generate(**inputs, max_new_tokens=job["max_new_tokens"], **job["options"])
    for p in (job["path"], wav): os.path.exists(p) and os.remove(p)
    return processor.batch_decode(out[:, inputs["input_ids"].shape[1]:], skip_special_tokens=True)[0].strip()
def worker():
    load()
    while True:
        job = work.get()
        t = time.time(); job["status"] = "running"
        try: job.update(status="done", text=run(job))
        except Exception as e: job.update(status="failed", error=repr(e)[:800])
        job["seconds"] = round(time.time() - t, 1)
threading.Thread(target=worker, daemon=True).start()
app = FastAPI()
@app.get("/health")
def health():
    free, total = torch.cuda.mem_get_info() if torch.cuda.is_available() else (0, 0)
    return {**state, "model": MODEL, "queued": work.qsize(), "gpu_free_gb": round(free / 2**30, 1), "gpu_total_gb": round(total / 2**30, 1),
            "gpu_used_by_mf_gb": round(torch.cuda.memory_allocated() / 2**30, 1) if torch.cuda.is_available() else 0}
# Greedy decoding on the 4-bit model fell into a loop on the first real song (one chord pair
# repeated to the token limit), hence a mild repetition penalty by default. The caller may tune
# these few, and nothing else.
GENERATION = {"do_sample": False, "repetition_penalty": 1.1, "no_repeat_ngram_size": 0, "temperature": 1.0, "top_p": 1.0}
@app.post("/describe")
async def describe(audio: UploadFile = File(...), prompt: str = Form(DEFAULT), max_new_tokens: int = Form(1024), options: str = Form("{}")):
    if state["status"] == "failed": raise HTTPException(503, state["error"])
    fd, path = tempfile.mkstemp(suffix=os.path.splitext(audio.filename or "")[1] or ".audio")
    with os.fdopen(fd, "wb") as f: f.write(await audio.read())
    asked = json.loads(options or "{}")
    opts = {k: type(v)(asked.get(k, v)) for k, v in GENERATION.items()}
    if not opts["do_sample"]: opts.pop("temperature"); opts.pop("top_p")
    if not opts["no_repeat_ngram_size"]: opts.pop("no_repeat_ngram_size")
    job = {"id": str(uuid.uuid4()), "status": "queued", "path": path, "prompt": prompt[:4000], "max_new_tokens": max(64, min(2048, max_new_tokens)),
           "options": opts, "created": time.time()}
    jobs[job["id"]] = job; work.put(job)
    return {"id": job["id"], "status": "queued", "position": work.qsize()}
@app.get("/result/{job_id}")
def result(job_id: str):
    job = jobs.get(job_id) or {}
    if not job: raise HTTPException(404, "unknown job")
    return {k: job.get(k) for k in ("id", "status", "text", "error", "seconds")}
