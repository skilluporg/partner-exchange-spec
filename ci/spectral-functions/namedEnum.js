export default (_input, _options, context) => {
  const [root, section, , key] = context.path;
  const named =
    context.path.length === 4 && root === "components" && section === "schemas" && key === "enum";
  return named ? [] : [{ message: "Move this enum to a named schema in components/schemas." }];
};
