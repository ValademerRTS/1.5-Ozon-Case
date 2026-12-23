"""Local SAGE inference. No query is sent to Hugging Face."""
import os

MODEL = "ai-forever/sage-fredt5-distilled-95m"
REV = "ed51b4a46603931380951a3d8456685c9215864f"


class SageLLMSpellchecker:
    def __init__(self, model_name=MODEL, device="cpu", threads=4):
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
        self.torch = torch
        torch.set_num_threads(threads)
        self.device = device
        path = os.environ.get("SAGE_MODEL") or model_name
        kwargs = {"revision": REV} if path == MODEL else {"local_files_only": True}
        self.tokenizer = AutoTokenizer.from_pretrained(path, **kwargs)
        self.model = AutoModelForSeq2SeqLM.from_pretrained(
            path, use_safetensors=True, **kwargs).to(device).eval()

    def correct(self, query):
        """Unmodified greedy decoding settings from the team's baseline."""
        if not query.strip():
            return ""
        inputs = self.tokenizer(query.strip(), return_tensors="pt").to(self.device)
        with self.torch.inference_mode():
            ids = self.model.generate(**inputs, max_new_tokens=64, num_beams=1)
        return self.tokenizer.decode(ids[0], skip_special_tokens=True).strip().rstrip(".,!?;:")

    def score(self, query, candidates):
        """Mean conditional log probability per token, in one teacher-forced pass."""
        torch = self.torch
        src = self.tokenizer(query, return_tensors="pt").to(self.device)
        # Model generates a capitalized sentence. Do not insert the input prefix
        # (token 50357) in the target. Score the final period as well.
        targets = [s.capitalize() + "." for s in candidates]
        batch = self.tokenizer(targets, padding=True, add_special_tokens=False,
                               return_tensors="pt").to(self.device)
        labels = batch.input_ids.masked_fill(batch.attention_mask == 0, -100)
        with torch.inference_mode():
            inputs = {k: v.expand(len(targets), -1) for k, v in src.items()}
            logits = self.model(**inputs, labels=labels, use_cache=False).logits
            loss = torch.nn.functional.cross_entropy(logits.transpose(1, 2), labels,
                                                     reduction="none")
            return (-loss.sum(1) / batch.attention_mask.sum(1)).tolist()
