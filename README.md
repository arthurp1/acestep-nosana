# acestep-nosana

A ready-to-run image of [ACE-Step 1.5](https://github.com/ace-step/ACE-Step-1.5) (song generation)
and [Music Flamingo](https://huggingface.co/nvidia/music-flamingo-2601-hf) (music description) for
a Nosana GPU node, so a wake does not reinstall PyTorch every time.

- `ACESTEP_API_KEY` (required) keys ACE's REST API on 8001 and the status page on 8002.
- `ACE_WEIGHTS` points at a mounted copy of `ACE-Step/Ace-Step1.5` (a Nosana HF resource);
  without it ACE downloads its own weights on first use.
- Music Flamingo listens on localhost and is reached through 8002 under `/mf/`.

Music Flamingo's weights are licensed for non-commercial use only.

Built by GitHub Actions on every push to `main` and published to
`ghcr.io/arthurp1/acestep-nosana`.
