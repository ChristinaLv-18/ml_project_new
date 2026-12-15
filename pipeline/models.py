from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.linear_model import LogisticRegression
from sklearn.dummy import DummyClassifier


def build_model(version, seed=42):
    if version == 'baseline':
        features = TfidfVectorizer(ngram_range=(1, 1), max_features=30)
    elif version == 'previous':
        features = TfidfVectorizer(ngram_range=(1, 1))
    elif version == 'candidate':
        features = FeatureUnion([
            ('word', TfidfVectorizer(ngram_range=(1, 2))),
            ('char', TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5)))])
    elif version == 'degraded':
        return Pipeline([('features', TfidfVectorizer()), ('classifier', DummyClassifier(strategy='most_frequent'))])
    else:
        raise ValueError('unknown model version')
    return Pipeline([('features', features), ('classifier', LogisticRegression(max_iter=1000, random_state=seed))])
