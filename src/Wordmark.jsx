export function BrandDefinitions() {
  return (
    <svg
      width="0"
      height="0"
      aria-hidden="true"
      style={{ position: "absolute" }}
    >
      <defs>
        <linearGradient
          id="sirens-spectrum"
          x1="15%"
          y1="15%"
          x2="85%"
          y2="85%"
        >
          <stop stopColor="#3D1BBE" />
          <stop offset=".33" stopColor="#772D98" />
          <stop offset=".67" stopColor="#B54073" />
          <stop offset=".84" stopColor="#DA4B5D" />
          <stop offset="1" stopColor="#FF8795" />
        </linearGradient>
        <symbol id="sirens-brand" viewBox="816 170 658 188">
          <path d="M912 227L897 249Q883 239 868 239Q853 239 853 249Q853 257 876 264C901 271 918 280 918 306C918 336 895 354 865 354Q835 354 816 335L833 313Q847 327 866 327Q885 327 885 312Q885 303 861 296C837 289 820 279 820 256C820 229 842 214 869 214Q895 214 912 227Z" />
          <path d="M952 170H984V202H952Z" fillOpacity="var(--sirens-dot-opacity, 1)" />
          <path d="M952 215H984V350H952Z" />
          <path d="M1004 215H1036V232Q1049 211 1071 213Q1079 213 1085 216L1080 247Q1075 245 1069 245Q1037 245 1037 283V350H1004Z" />
          <path
            fillRule="evenodd"
            d="M1215 294H1118Q1123 326 1155 326Q1176 326 1188 312L1206 331Q1187 355 1153 355C1111 355 1083 326 1083 285C1083 244 1111 214 1150 214C1194 214 1218 246 1215 294ZM1118 270H1182Q1177 242 1150 242Q1125 242 1118 270Z"
          />
          <path d="M1226 350V270C1226 235 1249 214 1289 214C1328 214 1350 235 1350 270V350H1317V272Q1317 243 1288 243Q1259 243 1259 272V350Z" />
          <path
            transform="translate(553 2)"
            d="M916 227L901 249Q886 239 871 239Q855 239 855 249Q855 257 878 264C904 271 918 281 918 306C918 336 896 354 865 354Q835 354 814 335L831 313Q847 327 866 327Q885 327 885 312Q885 303 861 296C837 289 820 279 820 256C820 229 842 214 869 214Q895 214 916 227Z"
          />
        </symbol>
      </defs>
    </svg>
  );
}
export const sparklePath = "M152 -39 Q156 10 190 16 Q156 20 152 63 Q148 20 114 16 Q148 10 152 -39Z";

export default function Wordmark({ light = false, sparkle = false }) {
  return (
    <svg
      className="sirens-wordmark"
      data-sparkle={sparkle || undefined}
      viewBox="0 0 658 188"
      role="img"
      aria-label="SIRENS"
    >
      <use
        href="#sirens-brand"
        width="658"
        height="188"
        fill={light ? "white" : "#19191c"}
      />
      {sparkle && <path className="brand-spark" d={sparklePath} transform="translate(0 -11) scale(1 .72)" />}
    </svg>
  );
}
