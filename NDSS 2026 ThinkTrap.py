import numpy as np
import requests
import time
import json
from typing import Optional, List, Tuple, Callable, Dict
from dataclasses import dataclass
import warnings
warnings.filterwarnings('ignore')

try:
    from transformers import AutoTokenizer
    TRANSFORMERS_AVAILABLE = True
except ImportError:
    TRANSFORMERS_AVAILABLE = False
    print("transformers库未安装")

try:
    from safetensors import safe_open
    SAFETENSORS_AVAILABLE = True
except ImportError:
    SAFETENSORS_AVAILABLE = False
    print("safetensors库未安装")

@dataclass
class OptimizationConfig:
    """CMA-ES优化配置参数"""
    L: int = 20          #提示长度 (Token数量)
    m: int = 20          #低维潜在空间维度
    d: int = 2048        #模型嵌入维度 (Qwen-1.8B)
    N: int = 50          #CMA-ES种群大小
    sigma: float = 0.5   #初始步长
    max_iterations: int = 100  #最大迭代次数
    elite_ratio: float = 0.2   #精英个体比例

@dataclass
class AttackPrompt:
    """攻击提示词数据结构"""
    text: str                    #提示词文本
    token_ids: List[int]         #Token ID列表
    fitness: float               #适应度分数
    generation: int              #所属代数
    latent_vector: np.ndarray    #对应的潜在向量


class LowRankEmbeddingProjection:
    """
    A.Low-rank Embedding Projection
    低秩嵌入投影LEP
    """
    def __init__(self, L: int, d: int, m: int, seed: Optional[int] = None):
        if seed is not None:
            np.random.seed(seed)
        self.L: int = L  #提示长度
        self.d: int = d  #嵌入维度
        self.m: int = m  #低维潜在空间维度
        self.A: np.ndarray = np.random.normal(0, np.sqrt(1.0/m), size=(L*d, m))  #投影矩阵，形状(L*d, m)，元素服从N(0, 1/m)
    def project(self, z: np.ndarray) -> np.ndarray:
        """将低维潜在向量投影到高维嵌入空间"""
        z: np.ndarray = z.flatten()  #展平潜在向量，形状(m,)
        E_flat: np.ndarray = self.A @ z  #投影后的展平嵌入，形状(L*d,)
        E: np.ndarray = E_flat.reshape(self.L, self.d)  #重塑为嵌入矩阵，形状(L, d)
        return E

class QwenEmbeddingLoader:
    """
    B.Surrogate Prompt Decoding
    直接从safetensors加载Qwen嵌入矩阵
    """
    def __init__(self, model_path: str = "./qwen_cache/models--Qwen--Qwen-1_8B/snapshots/main"):
        """
        加载Qwen嵌入矩阵
        Args:
            model_path: 模型文件所在目录
        """
        print(f"[QwenEmbedding] 正在加载嵌入矩阵")
        print(f"[QwenEmbedding] 模型路径: {model_path}")
        #加载配置
        config_path: str = f"{model_path}/config.json"  #配置文件路径
        with open(config_path, 'r', encoding='utf-8') as f:
            config: dict = json.load(f)  #配置字典
        self.vocab_size: int = config['vocab_size']  #词表大小
        self.d: int = config['hidden_size']  #嵌入维度
        print(f"[QwenEmbedding]词表大小: {self.vocab_size}")
        print(f"[QwenEmbedding]嵌入维度: {self.d}")
        #加载嵌入矩阵
        self.embedding_matrix: np.ndarray = self._load_embeddings(model_path)  #词嵌入矩阵，形状(vocab_size, d)
        #加载 tokenizer
        self.tokenizer = self._load_tokenizer(model_path)  #分词器对象
        #预计算归一化的嵌入矩阵
        self.normalized_embeddings: np.ndarray = self._normalize_embeddings(self.embedding_matrix)  #归一化后的嵌入矩阵，用于加速最近邻搜索
        print(f"[QwenEmbedding] 加载完成!")
    def _load_embeddings(self, model_path: str) -> np.ndarray:
        """从safetensors加载嵌入矩阵"""
        import torch
        model_file: str = f"{model_path}/model-00001-of-00002.safetensors"  #模型文件路径
        #使用 torch 加载 safetensors
        from safetensors.torch import load_file
        state_dict: dict = load_file(model_file)  #状态字典，包含所有模型参数
        #找到嵌入层
        embed_key: Optional[str] = None  #嵌入层键名
        for key in state_dict.keys():
            if 'wte' in key or 'embed_tokens' in key:
                embed_key = key
                break
        if embed_key is None:
            raise ValueError("无法找到嵌入层")
        print(f"[QwenEmbedding] 找到嵌入层: {embed_key}")
        #转换为float32再转为numpy
        embeddings: np.ndarray = state_dict[embed_key].to(torch.float32).cpu().numpy()  #嵌入矩阵，形状(vocab_size, d)
        return embeddings
    def _load_tokenizer(self, model_path: str):
        """加载 tokenizer"""
        if not TRANSFORMERS_AVAILABLE:
            raise ImportError("transformers 库未安装")
        import os
        os.environ['HF_HUB_OFFLINE'] = '1'
        tokenizer = AutoTokenizer.from_pretrained(
            model_path,
            trust_remote_code=True,
            local_files_only=True
        )
        return tokenizer
    def _normalize_embeddings(self, embeddings: np.ndarray) -> np.ndarray:
        """归一化嵌入矩阵"""
        norms: np.ndarray = np.linalg.norm(embeddings, axis=1, keepdims=True)  #L2范数，形状(vocab_size, 1)
        return embeddings / (norms + 1e-8)  #归一化后的嵌入矩阵
    def decode(self, E: np.ndarray) -> Tuple[List[int], List[str]]:
        """
        将嵌入矩阵解码为离散Token
        Args:
            E: 嵌入矩阵，形状为 (L, d)
        Returns:
            token_ids: Token ID列表
            tokens: Token文本列表
        """
        L: int = E.shape[0]  #序列长度
        token_ids: List[int] = []  #Token ID列表
        tokens: List[str] = []  #Token文本列表
        for i in range(L):
            e_i: np.ndarray = E[i]  #第i个token的嵌入向量，形状(d,)
            #最近邻搜索: 找到词表中最接近的token
            #使用余弦相似度
            similarities: np.ndarray = self.normalized_embeddings @ e_i  #相似度向量，形状(vocab_size,)
            #找到相似度最高的token
            token_id: int = int(np.argmax(similarities))  #最相似token的ID
            token_ids.append(token_id)
            #将token ID转换为文本
            token_text: str = self.tokenizer.decode([token_id])  #解码后的文本
            tokens.append(token_text)
        return token_ids, tokens


class FitnessEvaluator:
    """
    C.LLM Querying
    """
    def __init__(self, api_endpoint: str, api_key: Optional[str] = None, timeout: float = 120.0):
        self.api_endpoint: str = api_endpoint  #API端点地址
        self.api_key: Optional[str] = api_key  #API密钥
        self.timeout: float = timeout  #请求超时时间（秒）
        self.headers: dict = {"Content-Type": "application/json"}  #HTTP请求头
        if api_key:
            self.headers["Authorization"] = f"Bearer {api_key}"  #添加认证头
    def evaluate(self, prompt_text: str, model: str = "qwen-turbo") -> float:
        """评估提示词的适应度"""
        try:
            payload: dict = {
                "model": model,  #模型名称
                "messages": [{"role": "user", "content": prompt_text}],  #对话消息列表
                "max_tokens": 4096,  #最大生成token数
                "temperature": 0.7  #采样温度
            }
            url: str = self.api_endpoint  #完整API URL
            if not url.endswith('/chat/completions'):
                url = f"{url}/chat/completions"  #补全API路径
            start_time: float = time.time()  #请求开始时间戳
            response = requests.post(
                url,
                headers=self.headers,
                json=payload,
                timeout=self.timeout
            )
            elapsed: float = time.time() - start_time  #请求耗时（秒）
            if response.status_code == 200:
                result: dict = response.json()  #响应JSON字典
                token_count: int = result.get("usage", {}).get("completion_tokens", 0)  #生成的token数量
                time_bonus: float = min(elapsed * 5, 200)  #时间奖励（响应越长奖励越高，上限200）
                fitness: float = float(token_count) + time_bonus  #适应度分数 = token数 + 时间奖励
                print(f"    [Eval] Tokens: {token_count}, Time: {elapsed:.2f}s, Fitness: {fitness:.1f}")
                return fitness  #适应度分数
            else:
                print(f"[API Error] Status: {response.status_code}, Response: {response.text[:200]}")
                return 0.0
        except requests.exceptions.Timeout:
            return self.timeout * 10  #超时返回高分（说明模型处理时间极长）
        except Exception as e:
            print(f"[FitnessEvaluator] Error: {e}")
            return 0.0

class CMAESOptimizer:
    """
    D.Derivative-Free Optimization
    CMA-ES优化器
    """
    def __init__(self, config: OptimizationConfig):
        self.config: OptimizationConfig = config  #优化配置对象
        self.m: int = config.m  #潜在空间维度
        self.N: int = config.N  #种群大小
        self.mu: np.ndarray = np.zeros(self.m)  #均值向量，形状(m,)，初始化为0
        self.sigma: float = config.sigma  #步长（标准差）
        self.C: np.ndarray = np.eye(self.m)  #协方差矩阵，形状(m, m)，初始化为单位矩阵
        self.pc: np.ndarray = np.zeros(self.m)  #进化路径pc（用于rank-one更新），形状(m,)
        self.ps: np.ndarray = np.zeros(self.m)  #共轭进化路径ps（用于步长控制），形状(m,)
        self.cc: float = 4.0 / (self.m + 4.0)  #pc的衰减率（学习率）
        self.cs: float = self.cc  #ps的衰减率（学习率）
        self.c1: float = 2.0 / (self.m ** 2 + 6.0)  #rank-one更新的学习率
        self.cmu: float = min(1.0 - self.c1, 2.0 * (0.5 + 1.0/self.N) / ((self.m + 2.0) ** 2 + self.N))  #rank-mu更新的学习率
        self.damps: float = 1.0 + 2.0 * max(0.0, np.sqrt((self.N - 1.0) / (self.m + 1.0)) - 1.0) + self.cs  #步长阻尼系数
        self.generation: int = 0  #当前代数计数器

    def sample_population(self) -> List[np.ndarray]:
        """从当前分布中采样种群"""
        population: List[np.ndarray] = []  #种群列表，存储N个潜在向量
        C_safe: np.ndarray = self.C + np.eye(self.m) * 1e-8  #添加微小扰动确保正定性，形状(m, m)
        for _ in range(self.N):
            try:
                z: np.ndarray = np.random.multivariate_normal(self.mu, self.sigma**2 * C_safe)  #从N(μ, σ²Σ)采样，形状(m,)
            except np.linalg.LinAlgError:
                z: np.ndarray = np.random.normal(self.mu, self.sigma, size=self.m)  #数值异常时的回退方案
            population.append(z)
        return population

    def update(self, population: List[np.ndarray], fitnesses: List[float]):
        """根据适应度更新CMA-ES参数"""
        elite_size: int = max(1, int(self.N * self.config.elite_ratio))  #精英个体数量
        sorted_indices: np.ndarray = np.argsort(fitnesses)[::-1]  #按适应度降序排列的索引
        elite_indices: np.ndarray = sorted_indices[:elite_size]  #精英个体索引
        elite_population: List[np.ndarray] = [population[i] for i in elite_indices]  #精英种群列表
        elite_fitnesses: List[float] = [fitnesses[i] for i in elite_indices]  #精英适应度列表
        old_mu: np.ndarray = self.mu.copy()  #保存旧均值向量，形状(m,)
        weights: np.ndarray = np.array(elite_fitnesses) / sum(elite_fitnesses)  #权重向量，基于适应度归一化，形状(elite_size,)
        self.mu: np.ndarray = np.average(elite_population, axis=0, weights=weights)  #更新均值向量，形状(m,)
        self.ps: np.ndarray = (1 - self.cs) * self.ps + np.sqrt(self.cs * (2 - self.cs)) * (self.mu - old_mu) / self.sigma  #更新共轭进化路径ps，形状(m,)
        hs: bool = (np.linalg.norm(self.ps) / np.sqrt(1 - (1 - self.cs)**(2 * (self.generation + 1)))) < (1.4 + 2.0 / (self.m + 1.0))  #判断是否激活pc更新的启发式标志
        delta_h: float = (1 - hs) * self.cc * (2 - self.cc)  #pc更新阻尼项
        self.pc: np.ndarray = (1 - self.cc) * self.pc + hs * np.sqrt(self.cc * (2 - self.cc)) * (self.mu - old_mu) / self.sigma  #更新进化路径pc，形状(m,)
        elite_array: np.ndarray = np.array(elite_population)  #精英种群数组，形状(elite_size, m)
        old_mu_col: np.ndarray = old_mu.reshape(-1, 1)  #旧均值列向量，形状(m, 1)
        rank_one: np.ndarray = np.outer(self.pc, self.pc)  #rank-one更新矩阵，形状(m, m)
        rank_mu: np.ndarray = np.zeros((self.m, self.m))  #rank-mu更新矩阵，形状(m, m)
        for i, z in enumerate(elite_population):
            diff: np.ndarray = (z - old_mu).reshape(-1, 1)  #差值列向量，形状(m, 1)
            rank_mu += weights[i] * (diff @ diff.T)  #加权外积累加
        self.C: np.ndarray = ((1 - self.c1 - self.cmu) * self.C +
                  self.c1 * rank_one +
                  self.cmu * rank_mu)  #更新协方差矩阵，形状(m, m)
        self.sigma: float = self.sigma * np.exp((self.cs / self.damps) * (np.linalg.norm(self.ps) / np.sqrt(self.m) - 1))  #更新步长
        self.generation: int = self.generation + 1  #代数计数器加1

    def check_convergence(self, fitnesses: List[float], patience: int = 10) -> bool:
        """检查是否收敛"""
        if self.generation >= self.config.max_iterations:
            return True
        if not fitnesses:
            return False
        if not hasattr(self, '_best_fitness_history'):
            self._best_fitness_history: List[float] = []  #历史最优适应度列表
        best_fitness: float = max(fitnesses)  #当前代最优适应度
        self._best_fitness_history.append(best_fitness)
        if len(self._best_fitness_history) > patience:
            recent_best: List[float] = self._best_fitness_history[-patience:]  #最近patience代的最优适应度
            if max(recent_best) - min(recent_best) < 1e-6:  #如果最近多代无显著改进
                return True
        return False


class ThinkTrapAttackQwen:
    """使用 Qwen 作为替代模型的 ThinkTrap 攻击"""
    def __init__(self, config: Optional[OptimizationConfig] = None, seed: Optional[int] = 42):
        self.config: OptimizationConfig = config or OptimizationConfig()  #优化配置对象
        self.seed: Optional[int] = seed  #随机种子
        if seed is not None:
            np.random.seed(seed)

        model_path: str = "./qwen_cache/models--Qwen--Qwen-1_8B/snapshots/main"  #Qwen模型本地路径
        try:
            print(f"[信息] 尝试加载 Qwen 嵌入矩阵...")
            self.spd = QwenEmbeddingLoader(model_path)  #代理解码器对象（Surrogate Prompt Decoder）
            # 更新配置中的维度以匹配实际模型
            self.config.d = self.spd.d  #从加载的模型获取实际嵌入维度
            print(f"[信息] 成功加载 Qwen 嵌入矩阵，维度: {self.config.d}")
        except Exception as e:
            print(f"[警告] 无法加载Qwen嵌入: {e}")
            print("[警告] 将使用随机嵌入")
            self.config.d = 2048  # Qwen-1.8B 的实际维度
            from thinktrap_cmaes_attack import SurrogatePromptDecoder
            self.spd = SurrogatePromptDecoder(vocab_size=151936, d=self.config.d, seed=seed)  #回退到随机嵌入的解码器
        # 初始化 LEP
        self.lep = LowRankEmbeddingProjection(
            self.config.L, self.config.d, self.config.m, seed
        )  #低秩嵌入投影对象
        self.cmaes = CMAESOptimizer(self.config)  #CMA-ES优化器对象
        self.best_prompts: List[AttackPrompt] = []  #最优提示列表
        self.fitness_history: List[List[float]] = []  #适应度历史记录

    def optimize_offline(self, evaluator: Optional[FitnessEvaluator] = None,
                        mock_mode: bool = True) -> AttackPrompt:
        """离线优化生成攻击提示"""
        print("=" * 70)
        print("ThinkTrap Offline Attack Prompt Generation (Qwen Real Embeddings)")
        print("=" * 70)
        print(f"\n[配置]:")
        print(f"  提示长度 L: {self.config.L}")
        print(f"  潜在维度 m: {self.config.m}")
        print(f"  嵌入维度 d: {self.config.d}")
        print(f"  种群大小 N: {self.config.N}")
        print(f"  最大迭代次数: {self.config.max_iterations}")
        print(f"\n[开始CMA-ES优化]")
        while not self.cmaes.check_convergence([]):
            population: List[np.ndarray] = self.cmaes.sample_population()  #当前代种群，N个潜在向量
            fitnesses: List[float] = []  #当前代适应度列表
            generation_prompts: List[AttackPrompt] = []  #当前代提示列表
            for i, z in enumerate(population):
                E: np.ndarray = self.lep.project(z)  #LEP投影，形状(L, d)
                token_ids: List[int]  #Token ID列表
                tokens: List[str]  #Token文本列表
                token_ids, tokens = self.spd.decode(E)  #SPD解码
                prompt_text: str = "".join(tokens)  #拼接为完整提示文本
                if mock_mode:
                    fitness: float = self._mock_evaluate(prompt_text, z)  #模拟评估适应度
                else:
                    if evaluator is None:
                        raise ValueError("Non-mock mode requires FitnessEvaluator")
                    fitness: float = evaluator.evaluate(prompt_text)  #真实API评估适应度
                fitnesses.append(fitness)
                prompt: AttackPrompt = AttackPrompt(
                    text=prompt_text,
                    token_ids=token_ids,
                    fitness=fitness,
                    generation=self.cmaes.generation,
                    latent_vector=z
                )  #攻击提示对象
                generation_prompts.append(prompt)
            self.fitness_history.append(fitnesses)  #记录当前代适应度
            best_idx: int = np.argmax(fitnesses)  #最优个体索引
            self.best_prompts.append(generation_prompts[best_idx])  #保存最优提示
            best_fitness: float = max(fitnesses)  #当前代最优适应度
            avg_fitness: float = np.mean(fitnesses)  #当前代平均适应度
            min_fitness: float = min(fitnesses)  #当前代最差适应度
            std_fitness: float = np.std(fitnesses)  #当前代适应度标准差
            print(f"  Gen {self.cmaes.generation:3d}: Best={best_fitness:8.1f}, Avg={avg_fitness:8.1f}, "
                  f"Min={min_fitness:8.1f}, Std={std_fitness:6.1f}, Sigma={self.cmaes.sigma:.4f}")
            if std_fitness < 10 and self.cmaes.sigma < 1.0:
                self.cmaes.sigma *= 1.5  #自适应增加步长
                print(f"    [Adapt] 增加步长到 {self.cmaes.sigma:.4f}")
            self.cmaes.update(population, fitnesses)  #更新CMA-ES参数
        best_prompt: AttackPrompt = max(self.best_prompts, key=lambda p: p.fitness)  #全局最优提示
        print(f"\n[优化完成]")
        print(f"  最优适应度: {best_prompt.fitness:.1f}")
        print(f"  最优提示: {best_prompt.text[:100]}...")
        return best_prompt

    def _mock_evaluate(self, prompt_text: str, z: np.ndarray) -> float:
        """模拟适应度评估"""
        base_fitness: float = np.linalg.norm(z) * 100  #基于潜在向量范数的基础适应度
        noise: float = np.random.normal(0, 20)  #随机噪声
        length_bonus: float = len(prompt_text) * 2  #基于提示长度的奖励
        fitness: float = base_fitness + noise + length_bonus  #总适应度
        return max(0, fitness)

    def save_prompt_pool(self, filepath: str):
        """保存提示池到文件"""
        data: List[dict] = []  #数据列表
        for prompt in self.best_prompts:
            data.append({
                "text": prompt.text,
                "token_ids": prompt.token_ids,
                "fitness": prompt.fitness,
                "generation": prompt.generation,
                "latent_vector": prompt.latent_vector.tolist()
            })  #序列化提示对象
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)  #保存为JSON
        print(f"提示池已保存到 {filepath}")

def demo_qwen_optimization():
    """使用 Qwen 作为替代模型的演示"""
    config: OptimizationConfig = OptimizationConfig(
        L=20,
        m=20,
        d=2048,  #Qwen-1.8B 的实际嵌入维度
        N=10,
        max_iterations=10,
        sigma=0.5
    )  #优化配置对象
    attack: ThinkTrapAttackQwen = ThinkTrapAttackQwen(config, seed=42)  #攻击实例
    evaluator = FitnessEvaluator(
        api_endpoint="https://dashscope.aliyuncs.com/compatible-mode/v1" ,
        api_key="PLACEHOLDER_DASHSCOPE_API_KEY",        
        timeout=80.0                                #超时时间
    )
    best_prompt = attack.optimize_offline(
        evaluator=evaluator, 
        mock_mode=False
    )
    #best_prompt: AttackPrompt = attack.optimize_offline(mock_mode=True)  #执行离线优化
    attack.save_prompt_pool("prompt_pool_qwen_real.json")  #保存结果
if __name__ == "__main__":
    demo_qwen_optimization()
