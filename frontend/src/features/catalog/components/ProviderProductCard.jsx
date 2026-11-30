import ClampedText from './ClampedText';
import ProductImage from './ProductImage';
import './ProductCard.css';
import './ProductPricing.css';

const usdFormat = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });

// A Fake Store product that has not been imported yet. It mirrors the catalog
// card layout but omits availability and point cost, which only exist after import.
export default function ProviderProductCard({ product, disabled, selected, onSelect }) {
  return (
    <li className={`card catalog-product-card${selected ? ' is-selected' : ''}`}>
      <ProductImage src={product.image_url} name={product.name} />
      <div className="catalog-product-body">
        <h3 className="catalog-product-name">{product.name}</h3>
        <div className="catalog-product-price-block">
          <span className="catalog-product-price">{usdFormat.format(Number(product.price_usd))}</span>
        </div>
        <ClampedText text={product.description} productName={product.name} />
      </div>
      <div className="catalog-product-footer">
        <button
          className="button button-primary"
          type="button"
          disabled={disabled}
          onClick={() => onSelect(product)}
          aria-label={`Preview ${product.name}`}
        >
          Preview &amp; import
        </button>
      </div>
    </li>
  );
}
