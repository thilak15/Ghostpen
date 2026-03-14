"""Hashtag generation for Instagram posts."""

CATEGORY_HASHTAGS = {
    "ai_papers": [
        "#AIResearch", "#MachineLearning", "#DeepLearning", "#ArXiv",
        "#NeuralNetworks", "#AIPapers", "#MLPapers", "#ComputerScience",
        "#DataScience", "#TechResearch",
    ],
    "ai_methodologies": [
        "#AIMethodology", "#MLTechniques", "#DeepLearning", "#NeuralNets",
        "#ModelTraining", "#MLOps", "#AIEngineering", "#TechInnovation",
        "#MachineLearning", "#DataScience",
    ],
    "trending_ai": [
        "#AINews", "#TechTrends", "#AITrending", "#FutureOfAI",
        "#TechNews", "#ArtificialIntelligence", "#Innovation",
        "#EmergingTech", "#AIUpdate", "#BreakingTech",
    ],
    "ai_architectures": [
        "#AIArchitecture", "#SystemDesign", "#MLSystems", "#Transformers",
        "#ModelDesign", "#ScalableAI", "#MLInfra", "#AIEngineering",
        "#TechArchitecture", "#DeepLearning",
    ],
    "software_dev_ai": [
        "#AICoding", "#DevTools", "#CodingWithAI", "#SoftwareEngineering",
        "#AIForDevelopers", "#Programming", "#TechStack", "#CodeAssistant",
        "#DeveloperProductivity", "#AITools",
    ],
    "ai_startups": [
        "#AIStartups", "#TechStartups", "#StartupLife", "#VentureCapital",
        "#AIBusiness", "#Innovation", "#Entrepreneurship", "#TechFunding",
        "#StartupEcosystem", "#AIIndustry",
    ],
}

UNIVERSAL_HASHTAGS = [
    "#AI", "#ArtificialIntelligence", "#Tech", "#MachineLearning",
    "#Technology", "#Future", "#Innovation",
]


def get_base_hashtags(category: str) -> list[str]:
    """Get base hashtags for a content category."""
    category_tags = CATEGORY_HASHTAGS.get(category, [])
    return category_tags + UNIVERSAL_HASHTAGS[:3]
