"""A stand-in for PyTorch in tests: no graphics card, unless FAKE_TORCH_CARD says how much
video memory is free (in GB), in which case there is one."""
import os

float32 = "float32"
bfloat16 = "bfloat16"
float16 = "float16"


class cuda:  # noqa: N801
    @staticmethod
    def is_available():
        return bool(os.environ.get("FAKE_TORCH_CARD"))

    @staticmethod
    def empty_cache():
        pass

    @staticmethod
    def memory_reserved():
        return 0

    @staticmethod
    def mem_get_info():
        free = int(float(os.environ.get("FAKE_TORCH_CARD") or 0) * 1024 ** 3)
        return free, 24 * 1024 ** 3
